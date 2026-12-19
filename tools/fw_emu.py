#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the DPLAY command of firmware/sdr_fw.S on the PC before it goes to the card: the assembled code, instruction by
instruction, against a model of the host's feeder. Any load or store outside the memory DPLAY may use is an error (one such
load hung the card until a cold boot, 2026-12-18), and so is a sample that is lost, repeated or stale.
  tools/fw_emu.py [--cross PREFIX]        exit 0: all cases pass
Cycle costs are rough (1 per instruction, 22 per DC store): this checks logic, not timing."""
import argparse, random, re, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(); here = Path(__file__).resolve().parent.parent
ap.add_argument('--cross', default=str(here / '.toolchain/nds32/bin/nds32le-elf-')); a = ap.parse_args()
src = here / 'firmware/sdr_fw.S'
equ = {k: int(v, 0) for k, v in re.findall(r'^\.equ (\w+), (0x[0-9a-fA-F]+|\d+)\b', src.read_text(), re.M)}
with tempfile.TemporaryDirectory() as d:
    run = lambda *c: subprocess.run([a.cross + c[0], *map(str, c[1:])], check=True, capture_output=True, text=True).stdout
    run('as', '-EL', '-march=v3', '-mreduced-regs', '-mno-all-relax', '-o', d + '/p.o', src)
    run('ld', '--no-relax', '-Ttext', '0x91b000', '-e', '_start', '-o', d + '/p.elf', d + '/p.o')
    dis = run('objdump', '-d', '--no-show-raw-insn', d + '/p.elf')
sym = {n: int(x, 16) for x, n in re.findall(r'^([0-9a-f]+) <(\w+)>:', dis, re.M)}
M32 = 0xffffffff; sg = lambda v: v - (1 << 32) if v & 0x80000000 else v
prog = {}; order = []
for x, op, args in re.findall(r'^[ \t]*([0-9a-f]+):[ \t]+(\S+)[ \t]*(.*)$', dis, re.M):
    args = re.sub(r'<.*?>', '', args).strip(); t = []
    for p in (re.findall(r'\[[^\]]*\]|[^,\s]+', args)):
        if p[0] == '[':
            q = re.match(r'\[\$(\w+)(?:\s*\+\s*#(-?(?:0x)?[0-9a-f]+))?\]', p); t += [q[1], int(q[2] or '0', 0)] if q else [p]
        elif p[0] == '$': t.append(p[1:])
        elif p[0] == '#': t.append(int(p[1:], 0))
        else:
            try: t.append(int(p, 16))
            except ValueError: t.append(p)
    prog[int(x, 16)] = (op, t); order.append(int(x, 16))
nxt = dict(zip(order, order[1:]))
code = [x for x in order if x >= sym['dplay']][:-1]      # DPLAY and its end are last in the program
assert all(nxt[x] - x in (2, 4) for x in code), 'the disassembly has a gap: an instruction was not parsed'
OPS = equ['MAILBOX'] + equ['MB_OPS']; MB, DAC, R0, WORDS = equ['MAILBOX'], equ['MAILBOX'] + equ['MB_DAC'], equ['RING_D'], (equ['RING_D_END'] - equ['RING_D']) // 4
DC, TIMER, REGS = equ['TONE_DC'], equ['TIMER'], {equ[k] for k in ('TONE_DC', 'TONE_CTL', 'TONE_EN0', 'TONE_EN1', 'RST_CTRL')} | {equ['TX_ARM'], equ['TX_ARM'] + 8}
TAG = 0x4000; PULSE = [(equ['RST_CTRL'], 0x38048), (equ['RST_CTRL'], 0)]
class Bad(Exception): pass
def play(src, count, rate, maxus=100000, loop=False, feed=None, stop_at=None, rearm=0, endless=False, cyc0=1000, off=None):
    """feed: words the host delivers (default all). stop_at: cycle at which the host stops.
    endless: as the driver's transmit stream (maxus: how late it may be). cyc0: the cycle counter at the start. Returns end, played, output."""
    arms = []; mem = {DAC: rearm, DAC + 8: M32 & -1024, DAC + 12: M32 & -2, DAC + 16: round(128e6 * 256 / rate), DAC + 20: count, DAC + 24: maxus,
           DAC + 44: 0 if loop else TAG, DAC + 48: 0, DAC + 40: 0, DAC + 28: 4096 * endless, DAC + 52: 16 * round(128e6 * 256 / rate) * endless, MB + equ['MB_DONE']: 7}
    off = off or PULSE
    for i, (x, v) in enumerate((*off, (0, 0))): mem.update({OPS + 20 * i: x, OPS + 20 * i + 4: M32, OPS + 20 * i + 8: v})
    done = []; when = []; mine = {x for x, _ in off}
    for i in range(WORDS): mem[R0 + 4 * i] = random.getrandbits(32) & ~TAG | (TAG if random.random() < 0.5 else 0)   # a former run's words
    r = {f'r{i}': random.getrandbits(32) for i in (*range(11), 15)}; r.update(fp=MB, lp=0, gp=0, sp=0)
    avail = len(src) if feed is None else feed; wr = 0; out = []; cyc = cyc0; stopped = False; pc = sym['dplay']; steps = 0; period = mem[DAC + 16] / 256
    def host():
        nonlocal wr, stopped
        if stop_at is not None and cyc >= stop_at and not stopped:
            stopped = True
            if loop:
                for i in range(2048): mem[R0 + 4 * i] = TAG | 0x0ffe0c00
        while not stopped and wr < avail:
            k = min(2048, avail - wr); pad = (k + 31) // 32 * 32
            if wr - mem[DAC + 48] + pad > WORDS: break
            t = TAG if wr // WORDS % 2 else 0
            for i in range(pad): mem[R0 + 4 * ((wr + i) % WORDS)] = (src[wr + i] if i < k else 0) & ~TAG | t
            wr += k
    def load(ad):
        if ad == TIMER: return cyc // 128
        if not (ad & 3) and (MB <= ad < MB + 0x400 or 0x02043100 <= ad < 0x02043160 or R0 <= ad < R0 + 4 * WORDS or mem[DAC + 40] and ad in mine): return mem.get(ad, 0)
        raise Bad(f'load from {ad:08x} at {pc:x}')
    def store(ad, v):
        nonlocal cyc
        if mem[DAC + 40] and ad in mine: done.append((ad, v)); when.append(cyc); mem[ad] = v; return      # the host's list, after the end
        if ad == DC: cyc += 21; out.append(v)
        if equ['TX_ARM'] <= ad <= equ['TX_ARM'] + 8: cyc += 21; arms.append((ad - equ['TX_ARM'], v))
        if not (ad & 3) and (ad in REGS or MB <= ad < MB + 0x400 or 0x02043100 <= ad < 0x02043160): mem[ad] = v; return
        raise Bad(f'store to {ad:08x} at {pc:x}')
    host()
    while pc != sym['wait_cmd']:
        steps += 1; cyc += 1
        if steps > 60 * count + 200000 and not loop or steps > 60000000: raise Bad('does not end')
        if steps % 4096 == 0: host()
        op, t = prog[pc]; to = nxt.get(pc)                  # (none after the program's last jump)
        if op in ('movi', 'movi55'): r[t[0]] = t[1] & M32
        elif op == 'mov55': r[t[0]] = r[t[1]]
        elif op == 'sethi': r[t[0]] = t[1] << 12 & M32
        elif op == 'ori': r[t[0]] = r[t[1]] | t[2]
        elif op == 'andi': r[t[0]] = r[t[1]] & t[2]
        elif op == 'bitc': r[t[0]] = r[t[1]] & ~r[t[2]] & M32
        elif op == 'bitci': r[t[0]] = r[t[1]] & ~t[2] & M32
        elif op == 'addi': r[t[0]] = r[t[1]] + t[2] & M32
        elif op == 'add': r[t[0]] = r[t[1]] + r[t[2]] & M32
        elif op == 'sub': r[t[0]] = r[t[1]] - r[t[2]] & M32
        elif op == 'or': r[t[0]] = r[t[1]] | r[t[2]]
        elif op == 'xor': r[t[0]] = r[t[1]] ^ r[t[2]]
        elif op == 'slli': r[t[0]] = r[t[1]] << t[2] & M32
        elif op == 'slt': r[t[0]] = int(r[t[1]] < r[t[2]])
        elif op == 'slti': r[t[0]] = int(r[t[1]] < (t[2] & M32))
        elif op == 'lwi': r[t[0]] = load(r[t[1]] + t[2] & M32)
        elif op == 'lwi.bi': r[t[0]] = load(r[t[1]]); r[t[1]] = r[t[1]] + t[3] & M32
        elif op == 'swi': store(r[t[1]] + t[2] & M32, r[t[0]])
        elif op == 'mfsr': r[t[0]] = {'pfmc0': cyc & M32, 'msc_cfg': 4}[t[1].lower()]
        elif op in ('mtsr', 'isb', 'dsb'): pass
        elif op == 'j': to = t[0]
        elif op == 'beqz': to = t[1] if r[t[0]] == 0 else to
        elif op == 'bnez': to = t[1] if r[t[0]] else to
        elif op == 'bltz': to = t[1] if r[t[0]] & 0x80000000 else to
        elif op in ('beq', 'bne'): to = t[2] if (r[t[0]] == r[t[1]]) == (op == 'beq') else to
        else: raise Bad(f'instruction {op} at {pc:x} not modelled')
        if op == 'bltz' and to < pc and to in prog and sg(r['r1']) < -256 * 64: cyc += (-sg(r['r1']) >> 8) - 60          # don't spin through long waits
        pc = to
    if mem[MB + equ['MB_DONE']] != 8: raise Bad('MB_DONE not raised once')
    if done != list(off): raise Bad(f'the list that switches TX off: {len(done)} of {len(off)} writes, or others')
    if min(when[-1] - when[-2], cyc - when[-1]) < 8000: raise Bad('RST_CTRL pulse too short')
    if out[-1] != 0x0ffe0c00: raise Bad('the null was not written last')
    n = (len(out) - 1) // 4096 // rearm if rearm else 0                # whole groups of blocks; the last may be cut short
    if arms[:] != [(0, 0x01010101), (8, 0x01010101), (0, 0x111f1f01), (8, 0x111f1f00)] * (len(arms) // 4) or abs(len(arms) // 4 - n) > 1: raise Bad(f'{len(arms)} re-arm writes, {n} re-arms expected')
    return mem[DAC + 40], mem[DAC + 32], out[:-1], mem[DAC + 76], cyc
bad = 0
def case(name, want, *args, **kw):
    global bad
    s = args[0]; loop = kw.get('loop')
    try:
        end, n, out, tot, cyc = play(*args, **kw); exp = [s[i % len(s)] for i in range(len(out))]
        same = out == exp if not (loop and kw.get('stop_at')) else out[:kw['stop_at'] // 40] == exp[:kw['stop_at'] // 40]
        ok = want(end, n) and n == len(out) and same and tot == sum(out) & M32; msg = f'end {end}, played {n}, words {"OK" if same else "WRONG"}, sum {"OK" if tot == sum(out) & M32 else "WRONG"}'
    except Bad as e: ok, msg = False, str(e)
    bad += not ok; print(f'{"ok  " if ok else "FAIL"} {name}: {msg}', flush=True)
random.seed(1); W = lambda n: [random.getrandbits(32) & 0x0fff0fff for _ in range(n)]
for n in (1, 7, 8, 15, 16, 17, 4095, 4096, 4097, 4103, 4111, 4112, 4113, 8200, 24575, 24576, 24577, 24592, 49152, 49153, 61440, 100003):
    case(f'{n} samples', lambda e, p, n=n: e == 1 and p == n, W(n), n, 5e6)
case('feed stops at 40960 of 100000', lambda e, p: e == 4 and 40960 - 4096 - 16 <= p <= 40960, W(100000), 100000, 5e6, feed=40960)
case('feed stops at 49152, two whole laps', lambda e, p: e == 4 and p <= 49152, W(100000), 100000, 5e6, feed=49152)
case('re-arm every 4 blocks', lambda e, p: e == 1 and p == 100003, W(100003), 100003, 5e6, rearm=4)
case('re-arm every block, one ring repeated', lambda e, p: e == 1 and p == 60000, W(24576), 60000, 5e6, loop=True, rearm=1)
case('time limit 5 ms', lambda e, p: e == 3 and p < 35000, W(100000), 100000, 5e6, maxus=5000)
# 3 MS/s: the model is slower than the card
for name, kw in (('', {}), (', cycle counter wraps', dict(cyc0=(1 << 32) - 3000000)), (', re-arm every 4 blocks', dict(rearm=4))):
    case('endless, 120000 samples, at most 2 ms late' + name, lambda e, p: e == 4 and 120000 - 4096 - 16 <= p <= 120000, W(120000), 1 << 20, 3e6, maxus=2000, endless=True, **kw)
case('endless, too fast: ends once 1 ms late', lambda e, p: e == 3 and p < 60000, W(120000), 1 << 20, 5e6, maxus=1000, endless=True)
OFF = [(0x83000000 + 4 * i, random.getrandbits(32)) for i in range(17)] + [(DC, 0x123)] + PULSE
case('the host\'s list after the last sample', lambda e, p: e == 1 and p == 9000, W(9000), 9000, 5e6, off=OFF)
case('the same after an empty ring, endless', lambda e, p: e == 4 and p <= 60000, W(60000), 1 << 20, 3e6, maxus=2000, endless=True, off=OFF)
case('one ring repeated', lambda e, p: e == 1 and p == 60000, W(24576), 60000, 5e6, loop=True)
case('one ring repeated, host stops it', lambda e, p: e == 4 and p < 80000, W(24576), 200000, 5e6, loop=True, stop_at=400000)
print('FAILED' if bad else 'all pass'); sys.exit(bad > 0)
