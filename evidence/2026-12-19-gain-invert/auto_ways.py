# mt-wifi-sdr evidence: ways of returning to the AGC, in one SDR session: is its digital gain (16 on LNA step 4, 10 on step 3) in force? Receive only.
#   sudo python3 -I auto_ways.py OUT.json     Digital gain in force = noise on the single tap minus noise on the dual tap. Exit code 10: a faulty session.
import fcntl, json, mmap, os, random, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4')
def alarm(*_): raise TimeoutError('no samples')
signal.signal(signal.SIGALRM, alarm)
CS = (0x83000000, 0x83010000); N = 8192; WIN = np.hanning(N)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
rf = os.open('/sys/kernel/debug/mt7921_sdr/rf', os.O_RDWR)
def chain(c): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c))
def gain(l, p, d=0, man=1): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', man, l, p, d))
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def cap(c, mhz, rate=40, tap=None, blocks=400, skip=100):      # {chain: 5 % level dBFS}, zero runs, words
    chain(c); signal.setitimer(signal.ITIMER_REAL, 4)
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
        chain(c); af = np.abs(np.fft.fftfreq(N) * rate); BAND = [(af >= x - w) & (af <= x + w) for x, w in ((.05, .03), (.2, .05), (.5, .1), (1, .2))]; SIDE = (af >= 3) & (af <= 5)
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


R = {'T': [], 'dip': [], 'prof': [], 'first': []}; FL = {}
def save(): json.dump(R, open(sys.argv[1], 'w'))
def rfu(p, r, clear, set_):
    os.write(rf, f'{p:x} {r:x}'.encode()); v = int(os.pread(rf, 32, 0).split()[1], 16); os.write(rf, f'{p:x} {r:x} {(v & ~clear) | set_:x}'.encode())
def old(l, p, d):                        # the driver's way before the fix: the same writes, once
    for c in (0, 1): rfu(c, 0x768, 0xff800000, 0x80000000 | l << 27 | p << 23)
    for c in CS: op(c + 0x108, 0x3f000000, (d & 63) << 24); op(c + 0x150, 0x8070f000, 0x80000000 | l << 20); op(c + 0xd0, 0x0f000000, 0); op(c + 0xc4, 0x00f7f703, 3 | l << 8 | p << 12 | l << 16 | p << 20)
def new(l, p, d): gain(l, p, d)
GO = (0xc4, 0x108, 0x150, 0xd0); GM = (0x00f7f703, 0x3f000000, 0x8070f000, 0x0f000000); BASE = [[op(a + o) for o in GO] for a in CS]      # before the first gain call
def oldauto():                           # the driver's return to AGC before the fix: digital first, the force last
    for c in (0, 1):
        for k in (1, 2, 3, 0): op(CS[c] + GO[k], GM[k], BASE[c][k] & GM[k])
    for c in (0, 1): rfu(c, 0x768, 0xff800000, 0)
def newauto(): gain(*random.choice(((0, 0, 0), (7, 15, 5))), 0)                   # the values must not matter for auto
def liveauto():
    chain(0); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, NOW[0])); n = 0
    while n < 50: n += os.readv(fd, [buf]) // 8192
    newauto(); fcntl.ioctl(fd, 0x5302)
BACK = {'old auto': oldauto, 'fixed auto': newauto, 'fixed auto, live': liveauto}; AGC = {4: 16, 3: 10}      # AGC's digital gain by LNA step
def hold(c, d):                          # one chain: the whole manual set, LNA 0, LPF 0, digital d
    rfu(1 - c, 0x768, 0xff800000, 0x80000000)                                     # (A-die port 1 is chain 0)
    op(CS[c] + 0x108, GM[1], (d & 63) << 24); op(CS[c] + 0x150, GM[2], 0x80000000); op(CS[c] + 0xd0, GM[3], 0); op(CS[c] + 0xc4, GM[0], 3)
def let(c, order):
    for k in order: op(CS[c] + GO[k], GM[k], BASE[c][k] & GM[k])
def way(h, o):                           # h: digital gain held first per chain (None: not), o: the order of the release per chain
    for c in (0, 1):
        if h[c] is not None: hold(c, h[c])
    for c in (0, 1): let(c, o[c])
    for c in (0, 1): rfu(c, 0x768, 0xff800000, 0)
F = (0, 1, 2, 3); L = (1, 2, 3, 0)       # the force first, or last (the order before the fix)
BACK = {'old order': lambda: way((None, None), (L, L)), 'both 0x26, force first': lambda: way((0x26, 0x26), (F, F)), 'inverse 47/53, force first': lambda: way((47, 53), (F, F)), 'both 47, force first': lambda: way((47, 47), (F, F)),
        'ch0 47 force first, ch1 old': lambda: way((47, None), (F, L)), 'ch0 0x26 force first, ch1 old': lambda: way((0x26, None), (F, L)), 'both 0x26, ch0 first, ch1 last': lambda: way((0x26, 0x26), (F, L))}
TL = {w: [0, [0, 0], [{}, {}], 0] for w in BACK}
def back(m, rounds):
    for _ in range(rounds):
        for w in random.sample(list(BACK), len(BACK)):
            l, p, v = pick(m) if random.random() < .5 else (3, 0, 0); gain(l, p, v); BACK[w]()
            st = [op(a + 0x3ec) >> 28 & 7 for a in CS]; want = [AGC.get(x) for x in st]; f = [None, None]; z = 0
            if None in want: continue
            for x in range(4):
                a, r, _ = cap(0, m); b = cap(1, m)[0]; d = cap(2, m)[0]; g = [a[0] - d[0], b[1] - d[1]]; z = r if x == 0 else z
                f = [round(g[c], 1) if f[c] is None or abs(g[c] - want[c]) < abs(f[c] - want[c]) else f[c] for c in (0, 1)]
                if all(abs(f[c] - want[c]) <= 1.2 for c in (0, 1)): break
            t = TL[w]; t[0] += 1; t[3] += z; R.setdefault('back', []).append([w, m, l, p, v, f, st, z])
            for c in (0, 1):
                if abs(f[c] - want[c]) > 2.5: t[1][c] += 1; e = round(f[c]); t[2][c][e] = t[2][c].get(e, 0) + 1
def live(l, p, d):                       # the fixed driver, the gain changed while a stream runs
    chain(0); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, NOW[0])); n = 0
    while n < 50: n += os.readv(fd, [buf]) // 8192
    gain(l, p, d); fcntl.ioctl(fd, 0x5302)
WAY = {'old way': old, 'fixed': new, 'fixed, live': live}; NOW = [0]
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
LNA = ((3, 0), (4, 0), (4, 7), (2, 4), (1, 0), (3, 8))
last = None
random.seed()
def pick(m):                             # analog gain and a digital one whose noise neither clips nor rounds to zero, 3 dB or more from the last
    l, p = random.choice(LNA)
    if (m, l, p) not in FL: gain(l, p, 0); FL[m, l, p] = cap(2, m)[0]
    f = FL[m, l, p]; R2 = [x for x in range(-32, 32) if min(f.values()) + x > -62 and max(f.values()) + x < -20 and (last is None or all(abs(x - y) > 3 for y in last))]
    return l, p, random.choice(R2)
def block(way, m, n):
    global last; NOW[0] = m; miss = [0, 0]; zr = [0, 0]; big = [[], []]; far = 0
    for k in range(n):
        l, p, v = pick(m); auto = k % 3 == 2
        if auto: gain(3, 0, 0, 0); time.sleep(.01); v = 0 if l < 4 or p < 7 else v
        WAY[way](l, p, v); f, z = force(m, v)
        for c in (0, 1):
            if abs(f[c] - v) > 2.5: miss[c] += 1; big[c].append(round(f[c] - v))
            elif abs(f[c] - v) > .7: far += 1
        zr = [zr[c] + z[c] for c in (0, 1)]; R['T'].append([way, m, l, p, 'auto' if auto else last, v, f, z]); last = f
    print(f'  {m} {way:12s} missed ch0 {miss[0]:3d} ch1 {miss[1]:3d} of {n}   0.7-2.5 dB off {far}   zero runs {zr}   off by {big[0][:10]} / {big[1][:10]}', flush=True); return sum(miss)
def dips(tag):
    gain(4, 7, 0); d = dip(160, 6130, 0); R['dip'].append([tag, d]); return 'none' if d is None else f'{d[1]:.1f}/{d[2]:.1f}'
gain(3, 0, 0)
prone = block('old way', 5500, 30); R['prone'] = prone
if prone < 2: save(); sys.exit(0)
print('  *** PRONE, steps', [op(a + 0x3ec) >> 28 & 7 for a in CS], ' dip', dips('start'), flush=True)
for m in (6340, 5250, 5835): back(m, 60); save()
for w, t in TL.items(): print(f'  {w:31s} missed ch0 {t[1][0]:3d} ch1 {t[1][1]:3d} of {t[0]}   zero runs {t[3]}   in force when missed {t[2][0]} / {t[2][1]}', flush=True)
print('  dip', dips('end'), flush=True); save(); sys.exit(10)
