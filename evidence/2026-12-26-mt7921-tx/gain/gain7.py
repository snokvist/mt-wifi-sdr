# Does the PHY's manual gain index work once Wi-Fi's power tables are filled?  sudo python3 -I gain7.py OUTDIR   SDR mode up with SDR_TX=1 SDR_TX_FAST=1. TRANSMITS short carriers at 5825 MHz, strength 0, under 6 s in all.
# Approved by the owner on 2026-12-26: the 174 values of the list, written with the carrier off; index 8 16 24 30 only; stop at 3 dB above today's level; everything back.
import os
src = open(os.path.dirname(os.path.abspath(__file__)) + '/gain1.py').read(); exec(compile(src[:src.index("V = [('as always'")], 'gain1', 'exec'))
import hashlib
LIST = '~/dev/netgear/artifacts/mt7922-dma-2026-12-25/power-tables-2026-12-26.txt'; raw = open(LIST, 'rb').read(); assert hashlib.sha256(raw).hexdigest() == '7e1777ef04002f5e2e6b382488628f727741d21df0ec9d5e58206429f7279d60', 'another list'
TAB = [tuple(int(x, 16) for x in l.split()) for l in raw.decode().splitlines() if l and l[0] != '#']; assert len(TAB) == 174
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5825000000)); os.close(fd)
SEQ = [(0x820e3000, 0, 0x200)] + SEQ          # the driver's first entry: MAC receiver off, or no second start comes on (gain3-1, gain7-1)
regs = list(dict.fromkeys([a for a, _, _ in SEQ])); before = {a: phy(a) for a in regs + [RST]}; res = []; rc = 1; rx = None; total = 0.; filled = False
def off():
    signal.alarm(0); bad = []
    for a, v in [(a, before[a]) for a in reversed(regs)] + [(RST, 0x38048), (RST, before[RST])]:
        try: wr(a, ~0, v)
        except OSError as e: bad.append((hex(a), str(e)))
    bad += [hex(a) for a in before if phy(a) != before[a]]
    if bad: raise RuntimeError(f'PHY registers not back: {bad}: run sdr-down')
signal.signal(signal.SIGALRM, lambda *_: sys.exit('too long')); signal.signal(signal.SIGINT, lambda *_: sys.exit('stopped'))
def table(i):
    '''carrier off only; i: 1 = ours, 2 = Wi-Fi's'''
    global filled
    if phy(0x8308fc00) & 1 << 30: raise RuntimeError('the carrier is on: nothing written')
    filled = True
    for w in TAB: wr(w[0], ~0, w[i])
    bad = [f'{w[0]:08x} {phy(w[0]):08x}' for w in TAB if phy(w[0]) != w[i]]
    if i == 1: filled = bool(bad)
    return bad
try:
    if before[0x8308fc00] & 1 << 30: raise RuntimeError('a carrier is on already')
    now = [w for w in TAB if phy(w[0]) != w[1]]; say(len(TAB) - len(now), 'of 174 words hold our known value')
    if len(now) > 4: raise RuntimeError('other values than expected: ' + ' '.join(f'{w[0]:08x}' for w in now[:8]))
    TAB = [w for w in TAB if w not in now]; rx = Rx(5820, 0); time.sleep(.3)
    def carrier(idx):
        global total
        word = 0x00274027 if idx is None else 0x00270027 | idx << 8
        if filled and idx not in (8, 16, 24, 30): raise RuntimeError('not an approved index')
        S = [(a, c, word if a in (0x8300c000, 0x8301c000) else v) for a, c, v in SEQ]
        for k in range(5):
            if total > 5: raise RuntimeError('time is up')
            signal.alarm(3); t0 = time.time(); ok = False
            try:
                for x in S: wr(*x)
                time.sleep(.03); ok = bool(rf(1, 0x1a4) & 32)
                if ok: t1 = time.time(); w = {f'{a:08x}': f'{phy(a):08x}' for a in (0x8300c000, 0x8300c774, 0x8300c77c, 0x8300c794, 0x8300c7c0, 0x8300c7d0, 0x8300c7f4, 0x8301c7f4, 0x83007370, 0x83007388)}; w.update({f'{p} {r:03x}': f'{rf(p, r):08x}' for p in (0, 1) for r in (0x5ec, 0x600, 0xfd4)}); time.sleep(max(0, t1 + .12 - time.time())); t2 = time.time()
            finally: off(); total += time.time() - t0
            if ok: break
        if not ok: raise RuntimeError('the carrier did not come on')
        f, P, top = rx.psd(t1, t2); on = abs(f - 5825) < .3; far = (f > 5811.5) & (f < 5817.5) & (abs(f - 5820) > .5)
        r = dict(index=idx, tables=filled, level=[round(float(db(P[c][on].sum())), 2) for c in (0, 1)], beside=[round(float(db(P[c][far].mean())), 1) for c in (0, 1)], top=float(top), words=w); res.append(r)
        say(f"tables {'Wi-Fi' if filled else 'ours '} index {'as always' if idx is None else idx}: {r['level']} dBFS, beside {r['beside']}, top {top:.2f} | c77c {w['8300c77c']} c7d0 {w['8300c7d0']} c7f4 {w['8300c7f4']} {w['8301c7f4']} 7370 {w['83007370']} 7388 {w['83007388']} | A-die 5ec {w['0 5ec']} {w['1 5ec']} fd4 {w['0 fd4']} {w['1 fd4']}"); return r
    for k in range(3): carrier(None)          # nothing is tried before plain starts work
    for turn in (1, 2):
        ref = carrier(None)['level']; bad = table(2); say(f'tables filled, {len(bad)} words did not take the value', bad[:12])
        for i in (8, 16, 24, 30):
            lv = carrier(i)['level']
            if any(a > b + 3 for a, b in zip(lv, ref)): raise RuntimeError(f'more than 3 dB above today: stopped at index {i}')
        bad = table(1); say(f'tables back, {len(bad)} not', bad[:6])
    carrier(None); rc = 0
except (RuntimeError, OSError) as e: say('STOPPED', repr(e))
finally:
    if filled:
        try: bad = table(1); say(f'tables back, {len(bad)} not', bad[:12])
        except (RuntimeError, OSError) as e: say('TABLES NOT BACK:', repr(e)); rc = 1
    say(f'carrier on for {total:.1f} s in all'); rx and rx.stop(); json.dump(res, open(OUT + '/gain7.json', 'w'))
sys.exit(rc)
