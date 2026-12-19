# mt-wifi-sdr evidence: how often does a GAIN call miss the digital gain, and what makes it stick? Receive only.
# 1. What makes closing the gain updates (0x83000124) take effect at once? Zero runs per 0.25 s of one 1.5 s stream after a 20 ms opening.
# 2. In a prone session: does the fixed driver set the digital gain where hardly any packet is detected (LNA 0, the emptiest frequencies)?
#   sudo python3 -I settle.py OUT.json PART1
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
def digital(v):
    for c in CS: op(c + 0x108, 0x3f000000, (v & 63) << 24)
AUTO = (16, 10)                          # what the AGC leaves in the digital gain of chain 0 / 1
def oldof(a, c): return AUTO[c] if a == 'auto' else a
def meas(a, b):                          # per chain: 0 right, 1 old gain kept, 2 unclear; and the zero runs of the first capture
    res = [2, 2]; runs = [0, 0]; raw = [0, 0]
    for c in (0, 1):
        for k in range(6):
            x, r, _ = quick(c, 5500); d = x - REF[c] - b; runs[c] = runs[c] if k else r; raw[c] = round(d, 1)
            if abs(d) < .5: res[c] = 0; break
            if abs(d - (oldof(a, c) - b)) < .5: res[c] = 1; break
    return res + runs + raw
def rfw(p, r, clear, v): x = (rfr(p, r) & ~clear) | v; os.write(rf, f'{p:x} {r:x} {x:x}'.encode())
def old(v):                              # the GAIN call as the driver did it before the fix, LNA 3, LPF 0
    for p in (0, 1): rfw(p, 0x768, 0xff800000, 0x80000000 | 3 << 27)
    for c in CS:
        for o, m, x in ((0x108, 0x3f000000, (v & 63) << 24), (0x150, 0x8070f000, 0x80000000 | 3 << 20), (0xd0, 0x0f000000, 0), (0xc4, 0x00f7f703, 3 | 3 << 8 | 3 << 16)): op(c + o, m, x)
def new(v): gain(3, 0, v)
def sure(a):                             # a start value that is really in force; 20 first, so that the driver sees a change
    gain(3, 0, 20); gain(3, 0, 0 if a == 'auto' else a)
    if a == 'auto': gain(3, 0, 0, 0); time.sleep(.01); return True
    return meas(99, a)[:2] == [0, 0]
PAIRS = ((8, 0), (0, 4), ('auto', 0))
def test(name, how, at, rounds):
    T = []; skip = 0
    for _ in range(rounds):
        for a, b in PAIRS:
            if not sure(a): skip += 1; continue
            if at != 5500: stream(at, 200)
            how(b); T.append([str(a), b, *meas(a, b)])
    f = lambda c, v: sum(x[2 + c] == v for x in T); R[f'{name} {at}'] = T
    print(f'  {name} at {at}: old gain kept ch0 {f(0, 1):3d}  ch1 {f(1, 1):3d}  unclear {f(0, 2)}/{f(1, 2)}  of {len(T)}, start value not in force {skip}', flush=True); return f(0, 1) + f(1, 1)
def profile(m, t=1.5):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0; P = [0] * int(4 * t)
    while n < 19531 * t:
        k = os.readv(fd, [buf]) // 8192; w = A[:k * 2048]; e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); P[min(len(P) - 1, n * 4 // 19531)] += int(((e[1::2] - e[::2]) >= 8).sum()); n += k
    fcntl.ioctl(fd, 0x5302); return P
def close(): op(GATE, F, 0)
def tune(m): fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', m * 1000000))
def again(n, t):
    for _ in range(n): time.sleep(t); close()
def steps():
    for v in (7, 3, 1, 0): op(GATE, F, v << 24)
E = {'closed once': lambda m: close(), 'closed, 300 ms wait': lambda m: (close(), time.sleep(.3)), 'closed 5 times, 5 ms apart': lambda m: (close(), again(4, .005)), 'closed in steps 7 3 1 0': lambda m: steps(),
     'closed, short stream': lambda m: (close(), stream(m, 100)), 'closed, short stream, closed': lambda m: (close(), stream(m, 100), close()), 'closed, tuned again': lambda m: (close(), tune(m)), 'not opened': None}
gain(3, 0, 20); gain(3, 0); chain(0)
if sys.argv[2] == '1':
    R['close'] = []
    for m in (5250, 2437):
        for r in range(3):
            for nm in random.sample(list(E), len(E)):
                stream(m, 50)
                if E[nm]: op(GATE, F, F); time.sleep(.02); E[nm](m)
                R['close'].append([m, nm, profile(m)]); profile(m, .5)
        for nm in E: print(f'  {m} {nm:30s} ' + '   '.join(str(p) for a, b, p in R['close'] if a == m and b == nm), flush=True)
prone = test('old way', old, 5500, 16)
if prone < 2: json.dump(R, open(sys.argv[1], 'w')); sys.exit(0)
def rate(m):                             # gain updates a second, seen as zero runs while they are let through
    gain(0, 0); chain(0); op(GATE, F, F); stream(m, 400); p = sum(profile(m, 1)); close(); stream(m, 100); close(); return p
Q = sorted((rate(m), m) for m in (5600, 5680, 5740, 5835, 6050, 6340, 6420)); print('  updates/s at LNA 0:', ', '.join(f'{m}: {r}' for r, m in Q), flush=True); R['rate'] = Q
def oldq(v):
    for p in (0, 1): rfw(p, 0x768, 0xff800000, 0x80000000)
    for c in CS:
        for o, g_, x in ((0x108, 0x3f000000, (v & 63) << 24), (0x150, 0x8070f000, 0x80000000), (0xd0, 0x0f000000, 0), (0xc4, 0x00f7f703, 3)): op(c + o, g_, x)
for _, m in Q[:3]:
    gain(0, 0, 20); gain(0, 0); ref = [float(np.median([quick(c, m)[0] for _ in range(7)])) for c in (0, 1)]
    for nm, how, N in (('old way', oldq, 25), ('fixed driver', lambda v: gain(0, 0, v), 60)):
        T = []
        for _ in range(N):
            for a, b in PAIRS:
                gain(0, 0, 20); gain(0, 0, 0 if a == 'auto' else a)
                if a == 'auto': gain(0, 0, 0, 0); time.sleep(.01)
                stream(m, 20); how(b); res = []
                for c in (0, 1):
                    v = 2
                    for k in range(6):
                        d = quick(c, m)[0] - ref[c] - b
                        if abs(d) < .6: v = 0; break
                        if abs(d - (oldof(a, c) - b)) < .6: v = 1; break
                    res.append(v)
                T.append(res)
        R[f'quiet {m} {nm}'] = T; print(f'  LNA 0 at {m}, {nm}: old gain kept ch0 {sum(x[0] == 1 for x in T)} ch1 {sum(x[1] == 1 for x in T)}  unclear {sum(x[0] == 2 for x in T)}/{sum(x[1] == 2 for x in T)}  of {len(T)}   (normal {ref[0]:.1f} / {ref[1]:.1f} dBFS)', flush=True)
json.dump(R, open(sys.argv[1], 'w')); sys.exit(10)
