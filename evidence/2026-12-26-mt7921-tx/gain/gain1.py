# Which A-die words follow the strength and gain settings we know?  sudo python3 -I gain1.py OUTDIR   SDR mode up with SDR_TX=1 SDR_TX_FAST=1. TRANSMITS a carrier at 5825 MHz, at most 7 s, strength 0 to 80.
import fcntl, json, os, signal, struct, sys, time
src = open(os.path.dirname(os.path.abspath(__file__)) + '/again2.py').read(); exec(compile(src[:src.index('def send(idx)')], 'again2', 'exec'))
START, TUNE, CHAIN = 0x40085301, 0x40085305, 0x40045306; TX = 0x8300c508; RST = 0x83080014; DC = (-1024 + 300) & 0xfff
SEQ = [(0x8300c000, ~0, 0x00274027), (0x8301c000, ~0, 0x00274027), (0x830ad4d0, ~0, 0x111f1f01), (0x830ad4d8, ~0, 0x111f1f00), (TX, 0xff0000, 0x80008000), (TX + 0x10000, 0xff0000, 0x80008000), (0x8308fc08, ~0, DC), (0x8308fc0c, ~0, 0x10122),
       (0x8308fc00, ~0, 0x80830000), (0x8300d008, 0xffff, 0x1dd0), (0x8301d008, 0xffff, 0x1d90), (0x83080004, ~0, 0xffffff), (0x83080008, ~0, 0xffffff), (0x83090004, ~0, 0xffffff), (0x83090008, ~0, 0xffffff), (0x8308fc20, ~0, 1), (0x8309fc20, ~0, 1),
       (0x8308fc0c, 0, 1), (0x8308fc0c, 1, 0), (0x8308fc00, 0, 1 << 30)]
wr = lambda a, c, s: phy(a, c & 0xffffffff, s)
allrf = lambda: {f'{p} {r:03x}': rf(p, r) for p in (0, 1) for r in list(range(0, 0x700, 4)) + list(range(0xb00, 0x1000, 4))}
def power(p): [wr(a, 0xff0000, p << 16 | 0x80008000) for a in (TX, TX + 0x10000)]
def gc(i): [wr(a, 0x7f00, i << 8) for a in (0x8300c000, 0x8301c000)]
def man(i): [wr(a, 0x0ff00000, 0 if i is None else 1 << 27 | i << 20) for a in (0x83007250, 0x83017250)]
V = [('as always', None, None), ('as always, again', None, None), ('strength 40', lambda: power(40), lambda: power(0)), ('strength 80', lambda: power(80), lambda: power(0)), ('c000 [14:8] = 8', lambda: gc(8), lambda: gc(0x40)), ('7250 manual 8', lambda: man(8), lambda: man(None)), ('as always, end', None, None)]
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5825000000)); os.close(fd)
regs = list(dict.fromkeys([a for a, _, _ in SEQ])) + [0x83007250, 0x83017250]; before = {a: phy(a) for a in regs + [RST]}; res = {'before': {f'{a:08x}': v for a, v in before.items()}, 'off': allrf()}; rc = 1; rx = None
def put_back():
    signal.alarm(0); bad = []
    for a, v in [(a, before[a]) for a in reversed(regs)] + [(RST, 0x38048), (RST, before[RST])]:
        try: wr(a, ~0, v)
        except OSError as e: bad.append((hex(a), str(e)))
    bad += [hex(a) for a in before if phy(a) != before[a]]; say(f'{time.time():.2f} tone off, {len(before)} registers back' + (f', NOT BACK: {bad}: run sdr-down' if bad else ''))
signal.signal(signal.SIGALRM, lambda *_: sys.exit('too long')); signal.signal(signal.SIGINT, lambda *_: sys.exit('stopped'))
try:
    if before[0x8308fc00] & 1 << 30: raise RuntimeError('a tone is on already')
    rx = Rx(5820, 0); time.sleep(.3); q = time.time(); f, off, _ = rx.psd(q - .15, q - .02); b = abs(f - 5825) < .3; say('off: %.1f / %.1f dBFS' % tuple(db(off[c][b].sum()) for c in (0, 1)))
    for k in range(5):
        signal.alarm(8); t0 = time.time()
        try:
            for x in SEQ: wr(*x)
            time.sleep(.03); st = rf(1, 0x1a4)
            if not st & 32: say(f'try {k + 1}: did not come on ({st:08x})'); continue
            for name, on, undo in V:
                if on: on()
                time.sleep(.08); t1 = time.time(); d = allrf(); t2 = time.time(); f, P, top = rx.psd(t1, min(t2, t1 + .3)); lv = [round(db(P[c][b].sum()), 1) for c in (0, 1)]
                if undo: undo(); time.sleep(.03)
                res[name] = d; res[name + ' level'] = lv; say(f'{name}: {lv[0]} / {lv[1]} dBFS, highest sample {top:.2f}, read in {t2 - t1:.2f} s')
            rc = 0; break
        finally: put_back()
    say('on for %.1f s' % (time.time() - t0))
except (RuntimeError, OSError) as e: say('STOPPED', repr(e))
finally:
    if rx: rx.stop()
    json.dump(res, open(OUT + '/gain1.json', 'w'))
A, B = res.get('as always', {}), res.get('as always, again', {}); same = [k for k in A if A[k] == B[k] == res.get('as always, end', {}).get(k)]; say(len(A), 'words,', len(same), 'steady')
for name in ('off', 'strength 40', 'strength 80', 'c000 [14:8] = 8', '7250 manual 8'):
    if name in res: say(name + ':', {k: f'{A[k]:08x}>{res[name][k]:08x}' for k in same if res[name][k] != A[k]})
sys.exit(rc)
