# mt-wifi-sdr evidence: which PHY register holds the width of the dip at the centre. Receive only.
#   sudo python3 -I dcreg.py ADDRS OUT.json [scan]      ADDRS: the addresses of the stock PHY scan (evidence/2026-12-17-5ghz)
# 160 MS/s, 6130 MHz, chain 0, LNA 4, LPF 7. Dip, all PHY words twice, dip again; with scan: one bit at a time in chain 0's CSD, each put back.
import fcntl, json, mmap, os, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4')
N = 8192; WIN = np.hanning(N); af = np.abs(np.fft.fftfreq(N) * 160); BAND = [(af >= x - w) & (af <= x + w) for x, w in ((.05, .03), (.2, .05), (.5, .1), (1, .2))]; SIDE = (af >= 3) & (af <= 5)
SKIP = {0xc4, 0xd0, 0xdc, 0x108, 0x150}                 # gain forces (GAIN ioctl), AGC table port
class Stall(Exception): pass
def alarm(*_): raise Stall()
signal.signal(signal.SIGALRM, alarm)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def stop():
    try: fcntl.ioctl(fd, 0x5302)
    except OSError: pass
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def dip(spectra=40, skip=.015):                         # dB at 0.05 0.2 0.5 1 MHz off centre against 3-5 MHz, and that side level; None: no samples
    signal.setitimer(signal.ITIMER_REAL, 4)
    try:
        fcntl.ioctl(fd, 0x40085301, struct.pack('II', 160, 6130)); t0 = time.monotonic(); P = []; acc = []; have = 0; last = None
        while len(P) < spectra:
            n = os.readv(fd, [buf]) // 8192 * 2048; k = struct.unpack('I', fcntl.ioctl(fd, 0x80045308, bytes(4)))[0]
            if k != last: acc = []; have = 0; last = k
            if time.monotonic() - t0 < skip: acc = []; have = 0; continue
            acc.append(A[:n].copy()); have += n
            if have >= N:
                x = np.concatenate(acc); m = len(x) // N; P += list(np.abs(np.fft.fft(cx(x[:m * N]).reshape(m, N) * WIN, axis=1)) ** 2); acc = [x[m * N:]]; have = len(acc[0])
        signal.setitimer(signal.ITIMER_REAL, 0); p = np.median(P, 0); side = np.median(p[SIDE]); return [round(float(10 * np.log10(np.mean(p[b]) / side)), 1) for b in BAND] + [round(float(10 * np.log10(side)), 1)]
    except (Stall, OSError) as e:
        signal.setitimer(signal.ITIMER_REAL, 0); print('   no samples:', repr(e), flush=True); return None
    finally: stop()
def off(d, e): return d is None or e is None or abs(d[1] - e[1]) > 1.5 or abs(d[2] - e[2]) > 1.2 or abs(d[4] - e[4]) > 1.5
ADDR = [int(x, 16) for x in open(sys.argv[1])]; R = {}
fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 1, 4, 7, 0)); fcntl.ioctl(fd, 0x40045306, struct.pack('I', 0))
R['dip'] = [dip(), dip()]; t = time.monotonic(); R['A'] = [op(a) for a in ADDR]; R['B'] = [op(a) for a in ADDR]; t = time.monotonic() - t; R['dip'].append(dip())
if None in R['dip']: raise SystemExit('no samples')
R['wide'] = R['dip'][0][2] < -5; print(f'  {"WIDE  " if R["wide"] else "narrow"} dip before, before, after the reading {R["dip"]}   two readings {t:.1f} s', flush=True); json.dump(R, open(sys.argv[2], 'w'))
if len(sys.argv) > 3 and R['wide']:
    print('  scan: one bit at a time; what moves the dip by more than 1.5 dB at 0.2 MHz or 1.2 dB at 0.5 MHz, or the noise by 1.5 dB', flush=True); R['hits'] = []; t0 = time.monotonic(); nb = 0; first = R['dip'][0]
    for o in list(range(0x100, 0x140, 4)) + list(range(0, 0x100, 4)) + list(range(0x140, 0x3e0, 4)):
        a = 0x83000000 + o
        if o in SKIP: continue
        v = op(a); base = dip()
        if base is None: raise SystemExit(f'{a:08x}: card gives no samples')
        if off(base, first): print(f'  {a:08x} before any change here the dip is {base}, at the start {first}', flush=True); first = base
        for b in range(32):
            m = 1 << b; op(a, m, (v ^ m) & m); g = op(a); d = None
            if g != v: d = dip(); nb += 1
            op(a, 0xffffffff, v) if g != v else None
            if g == v or not off(d, base): continue
            again = dip(); R['hits'].append([o, b, v, d, again]); print(f'  +{o:03x} bit {b:2d} {v:08x}->{g:08x}: {d}   put back: {again}{"   STAYS CHANGED" if off(again, base) else ""}', flush=True)
            if again is None: raise SystemExit('no samples after putting it back')
            base = again
    print(f'  {nb} bits in {time.monotonic() - t0:.0f} s', flush=True); json.dump(R, open(sys.argv[2], 'w'))
