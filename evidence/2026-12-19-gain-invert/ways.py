# mt-wifi-sdr evidence: ways of setting the digital gain, in one SDR session: misses, zero runs, the dip. Receive only.   sudo python3 -I ways.py OUT.json
# Digital gain in force = noise on the single tap minus noise on the dual tap (before the digital gain). Needs the "tap" switch, as taps_ways.py.
import fcntl, json, mmap, os, random, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4')
def alarm(*_): raise TimeoutError('no samples')
signal.signal(signal.SIGALRM, alarm)
CS = (0x83000000, 0x83010000); N = 8192; WIN = np.hanning(N)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def settap(t): open('/sys/kernel/debug/mt7921_sdr/tap', 'w').write(str(t))
def chain(c): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c))
def gain(l, p, d=0, man=1): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', man, l, p, d))
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def cap(c, mhz, rate=40, tap=None, blocks=400, skip=100):      # {chain: 5 % level dBFS}, zero runs, words
    chain(c); settap(0xff if tap is None else tap); signal.setitimer(signal.ITIMER_REAL, 4)
    try:
        fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, mhz))
        n = 0; W = []; E = []
        while n < skip: k = os.readv(fd, [buf]) // 8192; E.append(A[:k * 2048].copy()); n += k      # settling: only its zero runs count
        n = 0
        while n < blocks: k = os.readv(fd, [buf]) // 8192; W.append(A[:k * 2048].copy()); n += k
    finally: signal.setitimer(signal.ITIMER_REAL, 0); fcntl.ioctl(fd, 0x5302)
    w = np.concatenate(W); y = np.concatenate(E + W); e = np.flatnonzero(np.diff(np.concatenate(([0], (y == 0).view('i1'), [0])))); runs = int(((e[1::2] - e[::2]) >= 8).sum()); out = {}
    for j in ((0, 1) if c == 2 else (c,)):
        z = cx(w[j::2] if c == 2 else w); z = z[:len(z) // 2048 * 2048].reshape(-1, 2048); z = z - z.mean(1, keepdims=True)
        out[j] = float(np.percentile(10 * np.log10((np.abs(z) ** 2).mean(1) / 8192 ** 2 / 2 + 1e-12), 5))
    return out, runs, len(np.unique(w[:200000]))
def dip(rate, mhz, c, spectra=32, skip=.015):                         # dB at 0.05 0.2 0.5 1 MHz off centre against 3-5 MHz, and that side level; None: no samples
    signal.setitimer(signal.ITIMER_REAL, 4)
    try:
        chain(c); settap(0xff); af = np.abs(np.fft.fftfreq(N) * rate); BAND = [(af >= x - w) & (af <= x + w) for x, w in ((.05, .03), (.2, .05), (.5, .1), (1, .2))]; SIDE = (af >= 3) & (af <= 5)
        fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, mhz)); t0 = time.monotonic(); P = []; acc = []; have = 0; last = None
        while len(P) < spectra:
            n = os.readv(fd, [buf]) // 8192 * 2048; k = struct.unpack('I', fcntl.ioctl(fd, 0x80045308, bytes(4)))[0]
            if k != last: acc = []; have = 0; last = k
            if time.monotonic() - t0 < skip: acc = []; have = 0; continue
            acc.append(A[:n].copy()); have += n
            if have >= N:
                x = np.concatenate(acc); m = len(x) // N; P += list(np.abs(np.fft.fft(cx(x[:m * N]).reshape(m, N) * WIN, axis=1)) ** 2); acc = [x[m * N:]]; have = len(acc[0])
        signal.setitimer(signal.ITIMER_REAL, 0); p = np.median(P, 0); side = np.median(p[SIDE]); return [round(float(10 * np.log10(np.mean(p[b]) / side)), 1) for b in BAND] + [round(float(10 * np.log10(side)), 1)]
    except (TimeoutError, OSError) as e:
        signal.setitimer(signal.ITIMER_REAL, 0); print('   no samples:', repr(e), flush=True); return None
    finally:
        try: fcntl.ioctl(fd, 0x5302)
        except OSError: pass
def profile(m, t=5):
    chain(0); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0; P = [0] * (2 * t)
    while n < 19531 * t:
        k = os.readv(fd, [buf]) // 8192; w = A[:k * 2048]; e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); P[min(2 * t - 1, n * 2 // 19531)] += int(((e[1::2] - e[::2]) >= 8).sum()); n += k
    fcntl.ioctl(fd, 0x5302); return P


R = {'T': [], 'dip': [], 'prof': []}
def save(): json.dump(R, open(sys.argv[1], 'w'))
def force(m, want):                      # digital gain in force per chain: single tap minus dual tap beside it; up to 4 looks if it isn't the one wanted
    best = [None, None]; zr = None
    for k in range(4):
        one = [cap(c, m) for c in (0, 1) if best[c] is None or abs(best[c] - want) > .7] if k else [cap(0, m), cap(1, m)]
        zr = [x[1] for x in one] if k == 0 else zr; two = cap(2, m)[0]
        for o, _, _ in one:
            for c, l in o.items():
                x = l - two[c]
                if best[c] is None or abs(x - want) < abs(best[c] - want): best[c] = x
        if all(abs(b - want) <= .7 for b in best): break
    return [round(b, 1) for b in best], zr
WAY = {'present': lambda v: gain(3, 0, v), 'twice': lambda v: (gain(3, 0, v), gain(3, 0, v)), 'by 31': lambda v: (gain(3, 0, 31), gain(3, 0, v)),
       'by 31, twice': lambda v: (gain(3, 0, 31), gain(3, 0, v), gain(3, 0, v)), '31, 31, gain': lambda v: (gain(3, 0, 31), gain(3, 0, 31), gain(3, 0, v)),
       'by LNA 4 LPF 7 31': lambda v: (gain(4, 7, 31), gain(3, 0, v)), 'by 24': lambda v: (gain(3, 0, 24), gain(3, 0, v))}
last = [0, 0]
def block(way, m, n):
    global last; miss = [0, 0]; zr = [0, 0]; big = [[], []]
    for k in range(n):
        auto = k % 3 == 2; v = 0 if auto else random.choice([x for x in (0, 4, 8, 12) if all(abs(x - l) > 2.5 for l in last)] or [0])
        if auto: gain(3, 0, 0, 0); time.sleep(.01)
        WAY[way](v); f, z = force(m, v)
        for c in (0, 1):
            if abs(f[c] - v) > 2.5: miss[c] += 1; big[c].append(round(f[c] - v))
        zr = [zr[c] + z[c] for c in (0, 1)]; R['T'].append([way, m, 'auto' if auto else last, v, f, z]); last = f
    print(f'  {m} {way:18s} missed ch0 {miss[0]:3d} ch1 {miss[1]:3d} of {n}   zero runs {zr}   off by {big[0][:12]} / {big[1][:12]}', flush=True); return sum(miss)
def dips(tag):
    gain(4, 7, 0); d = dip(160, 6130, 0); R['dip'].append([tag, d]); return 'none' if d is None else f'{d[1]:.1f}/{d[2]:.1f}'
def prof(way, v=0):
    for m in (5250, 5500, 2437):
        gain(3, 0, 0, 0); time.sleep(.01); WAY[way](v); p = profile(m, 2); R['prof'].append([way, m, p]); print(f'  zero runs per 0.5 s after "{way}", {m}: {p}', flush=True)
gain(3, 0, 0); R['first'] = force(6130, 0)[0]; print('  first gain call: off by', R['first'], '  dip', dips('start'), flush=True); gain(3, 0, 0); last = force(6130, 0)[0]
prone = block('present', 5500, 30); R['prone'] = prone
block('by 31', 5500, 12); print('  dip after "by 31"', dips('by 31'), flush=True); last = [9, 9]
prof('by 31'); save()
if prone < 2: sys.exit(0)
print('  *** PRONE', flush=True); prof('present')
for m in (6340, 5500, 5835):
    for w in WAY: last = [99, 99]; block(w, m, 45); print(f'      dip {dips(w)}', flush=True)
    last = [99, 99]; block('present', m, 30); save()
sys.exit(10)
