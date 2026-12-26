# Fields of 0x8300c000 and 0x8300c508 (chain 1: + 0x10000): which one is the analog gain?  sudo python3 -I gain3.py OUTDIR   SDR mode up with SDR_TX=1 SDR_TX_FAST=1. TRANSMITS a carrier at 5825 MHz, one start a value, .2 s each, strength 0, a fifth of gain1's level.
import fcntl, json, os, signal, struct, sys, time
src = open(os.path.dirname(os.path.abspath(__file__)) + '/again2.py').read(); exec(compile(src[:src.index('def send(idx)')], 'again2', 'exec'))
START, TUNE, CHAIN = 0x40085301, 0x40085305, 0x40045306; TX = 0x8300c508; RST = 0x83080014; DC = (-1024 + int(os.environ.get('AMP', '60'))) & 0xfff
SEQ = [(0x820e3000, 0, 0x200), (0x8300c000, ~0, 0x00274027), (0x8301c000, ~0, 0x00274027), (0x830ad4d0, ~0, 0x111f1f01), (0x830ad4d8, ~0, 0x111f1f00), (TX, 0xff0000, 0x80008000), (TX + 0x10000, 0xff0000, 0x80008000), (0x8308fc08, ~0, DC), (0x8308fc0c, ~0, 0x10122),
       (0x8308fc00, ~0, 0x80830000), (0x8300d008, 0xffff, 0x1dd0), (0x8301d008, 0xffff, 0x1d90), (0x83080004, ~0, 0xffffff), (0x83080008, ~0, 0xffffff), (0x83090004, ~0, 0xffffff), (0x83090008, ~0, 0xffffff), (0x8308fc20, ~0, 1), (0x8309fc20, ~0, 1),
       (0x8308fc0c, 0, 1), (0x8308fc0c, 1, 0), (0x8308fc00, 0, 1 << 30)]
wr = lambda a, c, s: phy(a, c & 0xffffffff, s)
allrf = lambda: {f'{p} {r:03x}': rf(p, r) for p in (0, 1) for r in list(range(0, 0x700, 4)) + list(range(0xb00, 0x1000, 4))}
C000, C508 = 0x8300c000, 0x8300c508
F = {'c000 [6:0]': (C000, 0x7f, 0, [0, 8, 16, 24, 32, 36, 41, 43]), 'c000 [22:16]': (C000, 0x7f0000, 16, [0, 8, 16, 24, 32, 36, 41, 43]), 'c508 [6:0]': (C508, 0x7f, 0, [1, 2, 4, 8, 16, 32]), 'c508 [14:8]': (C508, 0x7f00, 8, [1, 2, 4, 8, 16, 32])}
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5825000000)); os.close(fd)
regs = list(dict.fromkeys([a for a, _, _ in SEQ])) + [0x83007250, 0x83017250]; before = {a: phy(a) for a in regs + [RST]}; res = {'before': {f'{a:08x}': v for a, v in before.items()}, 'off': allrf()}; rc = 1; rx = None
def put_back():
    signal.alarm(0); bad = []
    for a, v in [(a, before[a]) for a in reversed(regs)] + [(RST, 0x38048), (RST, before[RST])]:
        try: wr(a, ~0, v)
        except OSError as e: bad.append((hex(a), str(e)))
    bad += [hex(a) for a in before if phy(a) != before[a]]
    if bad: raise RuntimeError(f'NOT BACK: {bad}')
signal.signal(signal.SIGALRM, lambda *_: sys.exit('too long')); signal.signal(signal.SIGINT, lambda *_: sys.exit('stopped'))
try:
    if before[0x8308fc00] & 1 << 30: raise RuntimeError('a tone is on already')
    rx = Rx(5820, 0); time.sleep(.3); q = time.time(); f, off, _ = rx.psd(q - .15, q - .02); b = abs(f - 5825) < .3; say('off: %.1f / %.1f dBFS' % tuple(db(off[c][b].sum()) for c in (0, 1)))
    def one(name, extra):
        """a fresh start with EXTRA = (register, clear, set) for both chains; level and the A-die"""
        for k in range(5):
            signal.alarm(6)
            try:
                for i, x in enumerate(SEQ):
                    wr(*x)
                    if extra and x[0] & ~0x10000 == extra[0]: wr(x[0], extra[1], extra[2])
                time.sleep(.03)
                if not rf(1, 0x1a4) & 32: continue
                time.sleep(.06); t1 = time.time(); d = allrf(); time.sleep(max(0, t1 + .08 - time.time())); f, P, top = rx.psd(t1, t1 + .08); lv = [round(float(db(P[c][b].sum())), 1) for c in (0, 1)]; got = phy(extra[0]) if extra else 0
                res[name] = dict(level=lv, rf=d); return lv, top, got
            finally: put_back()
        return None
    lv, top, _ = one('ref', None); ref = lv; say('as always:', lv, 'highest sample %.2f' % top)
    if max(lv) < -40: raise RuntimeError('no tone')
    for k in range(3):
        r = one('ref', None)
        if r is None or abs(r[0][1] - ref[1]) > 1: raise RuntimeError(f'starts differ: {r and r[0]}')
    for name, (reg, clr, sh, vals) in F.items():
        for v in vals:
            r = one(f'{name} = {v}', (reg, clr, v << sh))
            if r is None: say(f'{name} = {v}: does not come on in 5 tries'); continue
            lv, top, got = r; say(f'{name} = {v}: {lv[0]} / {lv[1]} dBFS ({lv[0] - ref[0]:+.1f} / {lv[1] - ref[1]:+.1f}), read back {got:08x}')
            if max(lv[0] - ref[0], lv[1] - ref[1]) > 3: say('   3 dB above normal: no further value'); break
    r = one('ref, end', None); say('as always, end:', r and r[0]); rc = 0
except (RuntimeError, OSError) as e: say('STOPPED', repr(e))
finally:
    if rx: rx.stop()
    json.dump(res, open(OUT + '/gain3.json', 'w'))
A, B = res['ref']['rf'], res.get('ref, end', res['ref'])['rf']; same = [k for k in A if A[k] == B[k]]; say(len(same), 'steady words')
for name, o in res.items():
    if '=' in name: say(name + ':', {k: f'{A[k]:08x}>{o["rf"][k]:08x}' for k in same if o['rf'][k] != A[k]})
sys.exit(rc)
