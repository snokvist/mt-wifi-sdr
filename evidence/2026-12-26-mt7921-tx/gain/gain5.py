# Do the A-die's index bytes SET the transmit gain?  sudo python3 -I gain5.py OUTDIR   SDR mode up with SDR_TX=1 SDR_TX_FAST=1. TRANSMITS a carrier at 5825 MHz at strength 0, under 10 s in all.
# RESULT (gain5-1): not taken, all six read back old. Approved by the owner on 2026-12-26 with exactly these values: index 52 -> 48 in both ports, every other bit kept; written only while the carrier is off; the old values back at the end.
import os
src = open(os.path.dirname(os.path.abspath(__file__)) + '/gain1.py').read(); exec(compile(src[:src.index("V = [('as always'")], 'gain1', 'exec'))
OLD = {(0, 0x5ec): 0x80341343, (0, 0x60c): 0x2a340713, (0, 0x61c): 0x83348800, (1, 0x5ec): 0x80341343, (1, 0x60c): 0x2d340713, (1, 0x61c): 0x83348800}
NEW = {(0, 0x5ec): 0x80301303, (0, 0x60c): 0x2a300713, (0, 0x61c): 0x83308800, (1, 0x5ec): 0x80301303, (1, 0x60c): 0x2d300713, (1, 0x61c): 0x83308800}
ORDER = [52, 48, 52, 48, 52, 48, 52]; WATCH = [(p, r) for p in (0, 1) for r in (0x5ec, 0x60c, 0x61c, 0x600, 0x608, 0x610, 0x618, 0xfa0, 0xfcc, 0xfd0, 0xfd4)]
def rfw(p, r, v):
    if (p, r) not in OLD or v not in (OLD[p, r], NEW[p, r]): raise RuntimeError('not an approved value')
    with open(D + 'rf', 'w') as f: f.write(f'{p:x} {r:x} {v:x}')
def put(V):
    """carrier off only"""
    if phy(0x8308fc00) & 1 << 30: raise RuntimeError('the carrier is on: nothing written')
    for (p, r), v in V.items(): rfw(p, r, v)
    bad = [f'{p} {r:x}: {rf(p, r):08x}' for (p, r), v in V.items() if rf(p, r) != v]
    if bad: raise RuntimeError(f'reads back differently: {bad}')
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5825000000)); os.close(fd)
now = {k: rf(*k) for k in OLD}; diff = [f'{p} {r:x}: {v:08x}' for (p, r), v in now.items() if v != OLD[p, r]]
if diff: sys.exit(f'nothing written: other values than expected: {diff}')
regs = list(dict.fromkeys([a for a, _, _ in SEQ])); before = {a: phy(a) for a in regs + [RST]}; res = []; rc = 1; rx = None; total = 0.
def off():
    signal.alarm(0); bad = []
    for a, v in [(a, before[a]) for a in reversed(regs)] + [(RST, 0x38048), (RST, before[RST])]:
        try: wr(a, ~0, v)
        except OSError as e: bad.append((hex(a), str(e)))
    bad += [hex(a) for a in before if phy(a) != before[a]]
    if bad: raise RuntimeError(f'PHY registers not back: {bad}: run sdr-down')
signal.signal(signal.SIGALRM, lambda *_: sys.exit('too long')); signal.signal(signal.SIGINT, lambda *_: sys.exit('stopped'))
try:
    if before[0x8308fc00] & 1 << 30: raise RuntimeError('a carrier is on already')
    rx = Rx(5820, 0); time.sleep(.3)
    def level(a, b):
        f, P, top = rx.psd(a, b); on = abs(f - 5825) < .3; far = (f > 5811.5) & (f < 5817.5) & (abs(f - 5820) > .5); return [round(float(db(P[c][on].sum())), 2) for c in (0, 1)], [round(float(db(P[c][far].mean())), 1) for c in (0, 1)], float(top)
    q = time.time(); say('carrier off:', level(q - .2, q - .02))
    for i in ORDER:
        put(NEW if i == 48 else OLD); ok = False
        for k in range(5):
            if total > 8: raise RuntimeError('time is up')
            signal.alarm(3); t0 = time.time()
            try:
                for x in SEQ: wr(*x)
                time.sleep(.03); ok = bool(rf(1, 0x1a4) & 32)
                if ok: time.sleep(.15); t1 = time.time(); w = {f'{p} {r:03x}': f'{rf(p, r):08x}' for p, r in WATCH}; time.sleep(max(0, t1 + .25 - time.time())); t2 = time.time()
            finally: off(); total += time.time() - t0
            if ok: break
        if not ok: raise RuntimeError('the carrier did not come on')
        lv, far, top = level(t1, t2); res.append(dict(index=i, level=lv, beside=far, top=top, words=w)); kept = all(int(w[f'{p} {r:03x}'], 16) == v for (p, r), v in (NEW if i == 48 else OLD).items())
        say(f'index {i}: carrier {lv} dBFS, beside it {far} dB per bin, highest sample {top:.2f}, words kept while on: {kept}, try {k + 1}; 0xfcc/fd0/fd4', *[w[f'{p} {r}'] for p in '01' for r in ('fcc', 'fd0', 'fd4')])
    rc = 0
except (RuntimeError, OSError) as e: say('STOPPED', repr(e))
finally:
    try: put(OLD); say('old A-die values back and read back')
    except (RuntimeError, OSError) as e: say('A-DIE NOT BACK:', repr(e)); rc = 1
    say(f'carrier on for {total:.1f} s in all'); rx and rx.stop(); json.dump(res, open(OUT + '/gain5.json', 'w'))
for c in (0, 1):
    a, b = [[r['level'][c] for r in res if r['index'] == i] for i in (52, 48)]
    if a and b: say(f'antenna {c}: 48 against 52: {sum(b) / len(b) - sum(a) / len(a):+.2f} dB, spread within {max(max(a) - min(a), max(b) - min(b)):.2f}')
x = [{k: v for k, v in r['words'].items()} for r in res]; say('words that follow:', {k: (x[0][k], x[1][k]) for k in (x[0] if len(x) > 1 else ()) if all(y[k] == x[j % 2][k] for j, y in enumerate(x)) and x[0][k] != x[1][k]})
sys.exit(rc)
