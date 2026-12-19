# mt-wifi-sdr evidence: how often does a GAIN call miss the digital gain, and what makes it stick? Receive only.
# One SDR session: the first gain call, then 40 calls at each of three frequencies, each with a new digital gain; the level is measured at a quiet
# frequency (5500 MHz). If the session misses any, the remedies are compared in it, and registers are read in the missed and in the right state.
#   sudo python3 -I cluster.py OUT.json
import fcntl, json, mmap, os, struct, sys
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open(D + 'phy', os.O_RDWR); rf = os.open(D + 'rf', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4'); R = {}
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def rfr(p, r): os.write(rf, f'{p:x} {r:x}'.encode()); return int(os.pread(rf, 32, 0).split()[1], 16)
def chain(c): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c))
def gain(l, p, d=0, man=1): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', man, l, p, d))
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def cap(c, mhz, blocks=3000):           # {chain: (5 %, 50 %, 99.9 %)} in dBFS
    chain(c); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, mhz)); n = 0; W = []
    while n < 600: n += os.readv(fd, [buf]) // 8192     # 30 ms to settle
    n = 0
    while n < blocks: k = os.readv(fd, [buf]) // 8192; W.append(A[:k * 2048].copy()); n += k
    fcntl.ioctl(fd, 0x5302); w = np.concatenate(W); out = {}
    for j in ((0, 1) if c == 2 else (c,)):
        z = cx(w[j::2] if c == 2 else w); z = z[:len(z) // 2048 * 2048].reshape(-1, 2048); z = z - z.mean(1, keepdims=True)
        out[j] = [round(float(x), 2) for x in np.percentile(10 * np.log10((np.abs(z) ** 2).mean(1) / 8192 ** 2 / 2 + 1e-12), (5, 50, 99.9))]
    return out

import random, time
GATE = 0x83000124; F = 0x0f000000; CS = (0x83000000, 0x83010000)
def quick(c, mhz):                       # 5 % level, zero runs (8 words or more), seconds
    chain(c); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, mhz)); n = 0; W = []
    while n < 100: n += os.readv(fd, [buf]) // 8192
    n = 0
    while n < 400: k = os.readv(fd, [buf]) // 8192; W.append(A[:k * 2048].copy()); n += k
    fcntl.ioctl(fd, 0x5302); w = np.concatenate(W); e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); runs = int(((e[1::2] - e[::2]) >= 8).sum())
    z = cx(w).reshape(-1, 2048); z = z - z.mean(1, keepdims=True); return float(np.percentile(10 * np.log10((np.abs(z) ** 2).mean(1) / 8192 ** 2 / 2 + 1e-12), 5)), runs, len(w) / 40e6
def tune(m): fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', m * 1000000))
def gate(hold=0): op(GATE, F, F); time.sleep(hold); op(GATE, F, 0)
def dig():
    for c in CS: op(c + 0x108, 0x3f000000, 0x01000000); op(c + 0x108, 0x3f000000, 0)
def man(): gain(3, 0)
def nodet(bit, then=man):                # chain 0 CSD +0x11c: packet detect off while the gain is written
    was = op(0x8300011c) & bit; op(0x8300011c, bit, bit); then(); op(0x8300011c, bit, was)
V = {'present': man, 'same gain again': lambda: (man(), man()), 'digital 1, then 0': lambda: (man(), dig()), 'gate open, closed': lambda: (man(), gate()), 'gate open 20 ms': lambda: (man(), gate(.02)),
     'detect off, bit 4': lambda: nodet(1 << 4), 'detect off, bit 24': lambda: nodet(1 << 24), 'detect off, 24, dig twice': lambda: nodet(1 << 24, lambda: (man(), dig()))}
REF = (-63.0, -63.3); LAST = [0]
def off(want=0, m=5500): return [round(quick(c, m)[0] - REF[c] - want, 1) for c in (0, 1)]
def miss(o): return [abs(x) > 2.5 for x in o]
def stream(m, blocks=400):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0
    while n < blocks: n += os.readv(fd, [buf]) // 8192
    fcntl.ioctl(fd, 0x5302)
def dump(): return [op(0x83000000 + a) for a in range(0, 0x3e0, 4) if a != 0xdc] + [op(0x83010100 + a) for a in range(0, 0x40, 4)]
gain(3, 0); o = off(); o2 = off(); R['first'] = [o, o2]; hit = any(miss(o)); print(f'  first gain call: off by {o}, again {o2}{"   MISSED" if hit else ""}', flush=True)
R['calls'] = {}; tot = 0; worst = (0, 5250)
for m in (5250, 2437, 5500):
    L = []; seq = [8, 0, -8, 0, 'a', 4, 12, 0] * 5
    for d in seq:
        stream(m)
        if d == 'a': gain(3, 0, 0, 0); time.sleep(.01); gain(3, 0); o = off()
        else: gain(3, 0, d); o = off(d)
        L.append([d, *o])
        if any(miss(o)) and len(R.setdefault('dumps', [])) < 6: bad = dump(); gain(3, 0, 5); gain(3, 0); ok = off(); R['dumps'].append([miss(o), bad, miss(ok), dump()])
    n = [sum(abs(x[1 + c]) > 2.5 for x in L) for c in (0, 1)]; R['calls'][str(m)] = L; tot += sum(n); worst = max(worst, (sum(n), m))
    print(f'  set at {m}: missed ch0 {n[0]:2d} ch1 {n[1]:2d} of {len(L)}   ' + ' '.join(f'{x[0]}:{x[1]:+.0f}/{x[2]:+.0f}' for x in L if any(miss(x[1:])))[:150], flush=True)
if tot or hit:
    m = worst[1]; T = {v: [] for v in V}
    for _ in range(40):
        q = list(V); random.shuffle(q)
        for v in q: stream(m, 200); gain(3, 0, 0, 0); time.sleep(.01); V[v](); T[v].append(off())
    R['remedies'] = T
    for v, t in T.items(): print(f'    set at {m}, {v:26s} missed ch0 {sum(miss(x)[0] for x in t):2d} ch1 {sum(miss(x)[1] for x in t):2d} of {len(t)}', flush=True)
json.dump(R, open(sys.argv[1], 'w')); print(f'  total {tot}', flush=True)
