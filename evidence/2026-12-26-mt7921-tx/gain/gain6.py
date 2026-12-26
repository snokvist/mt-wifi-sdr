# What do the PHY words that followed Wi-Fi's power (gain4) show during our carrier? Reads only.  sudo python3 -I gain6.py OUTDIR   SDR mode up with SDR_TX=1 SDR_TX_FAST=1. TRANSMITS a carrier at 5825 MHz at strength 0, at most 8 s.
import os
src = open(os.path.dirname(os.path.abspath(__file__)) + '/gain1.py').read(); exec(compile(src[:src.index("V = [('as always'")], 'gain1', 'exec'))
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5825000000)); os.close(fd)
G = json.load(open('~/.cache/mt-tx/gain4-6/gain4.json')); WORDS = [int(k, 16) for k in G[0]['regs'] if k.startswith('83')]; say(len(WORDS), 'PHY words')
regs = list(dict.fromkeys([a for a, _, _ in SEQ])); before = {a: phy(a) for a in regs + [RST]}; res = []; rc = 1; rx = None; total = 0.
def off():
    signal.alarm(0); bad = []
    for a, v in [(a, before[a]) for a in reversed(regs)] + [(RST, 0x38048), (RST, before[RST])]:
        try: wr(a, ~0, v)
        except OSError as e: bad.append((hex(a), str(e)))
    bad += [hex(a) for a in before if phy(a) != before[a]]
    if bad: raise RuntimeError(f'PHY registers not back: {bad}: run sdr-down')
signal.signal(signal.SIGALRM, lambda *_: sys.exit('too long')); signal.signal(signal.SIGINT, lambda *_: sys.exit('stopped'))
snap = lambda W: {f'{a:08x}': f'{phy(a):08x}' for a in W}
try:
    if before[0x8308fc00] & 1 << 30: raise RuntimeError('a carrier is on already')
    t0 = time.time(); a = snap(WORDS); dt = time.time() - t0; say(f'read with the carrier off in {dt:.2f} s')
    if dt > 6: raise RuntimeError('too slow')
    for k in range(3):
        signal.alarm(8); t0 = time.time()
        try:
            for x in SEQ: wr(*x)
            time.sleep(.05); ok = bool(rf(1, 0x1a4) & 32)
            if ok: b = snap(WORDS)
        finally: off(); say(f'carrier on for {time.time() - t0:.2f} s, came on: {ok}')
        if ok: rc = 0; break
    if not rc:
        c = snap(WORDS); json.dump(dict(off=a, on=b, after=c), open(OUT + '/gain6.json', 'w'))
        for w in '8300c0e0 8301c0e0 83007370 83007388 8300738c 830073a0 830073ac 83007250 8300c000 8300c700 8300c704 8300c708 8300c70c 8300c710 8300c714 8300c780'.split(): say(w, 'off', a.get(w), 'on', b.get(w), 'after', c.get(w), '| Wi-Fi -8 -4 -1 1 4 dBm:', *[o['regs'].get(w) for o in G[:5]])
        say('changed by the carrier:', {w: (a[w], b[w]) for w in a if a[w] == c[w] != b[w]})
except (RuntimeError, OSError) as e: say('STOPPED', repr(e)); rc = 1
sys.exit(rc)
