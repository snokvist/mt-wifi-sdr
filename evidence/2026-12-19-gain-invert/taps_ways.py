# mt-wifi-sdr evidence: do other capture taps of chain 0 sit before the digital gain, and which way of setting it is never missed? Receive only.
#   sudo python3 -I taps_ways.py OUT.json TAPS(0/1) ADDRS     ADDRS: PHY words to log, one address a line. The gain updates are never opened.
# Ran on d3a13fe plus a debugfs switch "tap" (the tap of the single route), which isn't in the driver. Exit code 10: a faulty session.
import fcntl, json, mmap, os, random, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4')
def alarm(*_): raise TimeoutError('no samples')
signal.signal(signal.SIGALRM, alarm)
CS = (0x83000000, 0x83010000); MUX = 0x830ad448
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
        n = 0; W = []
        while n < skip: n += os.readv(fd, [buf]) // 8192
        n = 0
        while n < blocks: k = os.readv(fd, [buf]) // 8192; W.append(A[:k * 2048].copy()); n += k
    finally: signal.setitimer(signal.ITIMER_REAL, 0); fcntl.ioctl(fd, 0x5302)
    w = np.concatenate(W); e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); runs = int(((e[1::2] - e[::2]) >= 8).sum()); out = {}
    for j in ((0, 1) if c == 2 else (c,)):
        z = cx(w[j::2] if c == 2 else w); z = z[:len(z) // 2048 * 2048].reshape(-1, 2048); z = z - z.mean(1, keepdims=True)
        out[j] = float(np.percentile(10 * np.log10((np.abs(z) ** 2).mean(1) / 8192 ** 2 / 2 + 1e-12), 5))
    return out, runs, len(np.unique(w[:200000]))
R = {'T': []}; ADDR = [int(x, 16) for x in open(sys.argv[3])]
def save(): json.dump(R, open(sys.argv[1], 'w'))
if sys.argv[2] == '1':
    R['taps'] = []
    for rate, mhz in ((40, 6130), (80, 6130), (160, 6130)):
        for d in (-12, 0, 12):
            gain(3, 0, d); row = [round(cap(0, mhz, rate, t)[0][0], 1) for t in (0, 4, 8, 12)]; R['taps'].append([rate, d, row]); print(f'  taps 0/4/8/12 at {rate} MS/s, digital {d:+d}: {row}', flush=True)
    gain(3, 0, 0); print('  dual at digital 0:', {k: round(v, 1) for k, v in cap(2, 6130)[0].items()}, 'distinct words, taps 0/4/8/12', [cap(0, 6130, 40, t)[2] for t in (0, 4, 8, 12)], flush=True)
    R['first'] = None
else: gain(3, 0, 0); d = cap(2, 6130)[0]; R['first'] = [round(cap(c, 6130)[0][c] - d[c], 1) for c in (0, 1)]; print('  first gain call: off by', R['first'], flush=True)
REF = {}
def ref(m): r = [cap(2, m, blocks=800)[0] for _ in range(3)]; REF[m] = [min(x[c] for x in r) for c in (0, 1)]
def force(m, want):                                            # digital gain in force per chain (nearest reading to want of up to 5), zero runs of the first
    out = []; zr = []
    for c in (0, 1):
        best = None
        for k in range(5):
            l, r, _ = cap(c, m); x = l[c] - REF[m][c]; zr += [r] if k == 0 else []
            if best is None or abs(x - want) < abs(best - want): best = x
            if abs(best - want) < .6: break
        out.append(round(best, 1))
    return out, zr
def dig(v): [op(c + 0x108, 0x3f000000, (v & 63) << 24) for c in CS]
def frcA(v): gain(3, 0, v); [op(c + 0xc4, 3, 1) for c in CS]; [op(c + 0xc4, 3, 3) for c in CS]
WAY = {'present': lambda v: gain(3, 0, v), 'gain 31, gain': lambda v: (gain(3, 0, 31), gain(3, 0, v)), 'reg 31, gain': lambda v: (dig(31), gain(3, 0, v)),
       'reg 31, 2 ms, gain': lambda v: (dig(31), time.sleep(.002), gain(3, 0, v)), 'force A only, both': frcA}
last = [0, 0]
def block(way, m, n):
    global last; miss = [0, 0]; zr = [0, 0]; big = []
    for k in range(n):
        v = random.choice([x for x in (0, 8, 4, -6) if all(abs(x - l) > 2.5 for l in last)] or [0]); auto = k % 4 == 3
        if auto: gain(3, 0, 0, 0); time.sleep(.01); v = 0
        WAY[way](v); f, z = force(m, v); bad = [abs(f[c] - v) > 1.5 for c in (0, 1)]; miss = [miss[c] + bad[c] for c in (0, 1)]; zr = [zr[c] + z[c] for c in (0, 1)]
        R['T'].append([way, m, 'auto' if auto else last, v, f, z, [op(a) for a in ADDR]]); big += [f[c] - v for c in (0, 1) if bad[c]]; last = f
    print(f'  {m} {way:20s} missed ch0 {miss[0]:3d} ch1 {miss[1]:3d} of {n}   zero runs {zr}   off by {[round(x) for x in big][:14]}', flush=True); return sum(miss)
ref(5500); prone = block('present', 5500, 36); R['prone'] = prone; save()
if prone < 2: sys.exit(0)
print('  *** PRONE', flush=True)
for m in (5500, 6340, 2437, 5835):
    ref(m)
    for w in WAY: block(w, m, 40)
    block('present', m, 24); save()
sys.exit(10)
