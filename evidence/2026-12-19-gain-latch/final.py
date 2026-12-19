# verify.txt: the first lines of final.py, with the 20 ms version of the fix (no steps).
# mt-wifi-sdr evidence: how often does a GAIN call miss the digital gain, and what makes it stick? Receive only.
# The fixed driver against the old way of setting the gain (the same register writes through debugfs) in one SDR session; a session where the old
# way keeps the old gain at least twice in 96 is prone (exit code 10), and there the fixed driver has to set it every time.
#   sudo python3 -I final.py OUT.json PROFILE      PROFILE 1: also count the zero runs after a gain call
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
ok = True
for l, p in ((0, 0), (2, 4), (4, 8), (3, 0)):      # the steps end at the analog gain asked for
    gain(l, p, 7); gain(l, p, 0); ok &= all(rfr(c, 0x768) >> 23 == 0x100 | l << 4 | p for c in (0, 1))
print('  analog gain after the steps', 'right' if ok else 'WRONG', flush=True)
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
new(0); first = meas('auto', 0); R['first'] = first; print(f'  first gain call: {"right" if first[:2] == [0, 0] else "WRONG"} {first}', flush=True)
def profile(m, t=5):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0; P = [0] * (2 * t)
    while n < 19531 * t:
        k = os.readv(fd, [buf]) // 8192; w = A[:k * 2048]; e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); P[min(2 * t - 1, n * 2 // 19531)] += int(((e[1::2] - e[::2]) >= 8).sum()); n += k
    fcntl.ioctl(fd, 0x5302); return P
if sys.argv[2] == '1':
    print('  zero runs per 0.5 s after START, chain 0; each is about 1.3 us'); R['runs'] = {}
    for m in (5500, 2437, 5250): chain(0); p = profile(m); R['runs'][f'{m} before any change'] = p; print(f'    {m} before any change {p}', flush=True)
    for m in (5500, 2437, 5250):
        for nm, v in (('same gain', 0), ('gain changed', 4), ('gain changed', 0)):
            if nm == 'same gain': new(0)
            chain(0); stream(m, 50); t0 = time.monotonic(); new(v); ms = (time.monotonic() - t0) * 1e3; p = profile(m); R['runs'][f'{m} {nm} {v}'] = [ms, p]; print(f'    {m} {nm:12s} {p}   the call took {ms:.0f} ms', flush=True)
        new(0)
prone = test('old way', old, 5500, 16)
if prone < 2: json.dump(R, open(sys.argv[1], 'w')); sys.exit(0)
test('fixed driver', new, 5500, 50); test('fixed driver', new, 2437, 30); test('old way', old, 5500, 16)
def rnd(rounds):                         # any change of at least 2 dB between these, also with other analog gains before
    T = []
    for _ in range(rounds):
        a, b = random.sample((-4, 0, 2, 5, 8, 12, 16), 2); gain(random.randrange(5), random.randrange(9), 20); gain(3, 0, a); gain(3, 0, b); T.append([a, b, *meas(a, b)])
    print(f'  fixed driver, random changes: old gain kept ch0 {sum(x[2] == 1 for x in T)} ch1 {sum(x[3] == 1 for x in T)}  unclear {sum(x[2] == 2 for x in T)}/{sum(x[3] == 2 for x in T)}  of {len(T)}', flush=True); R['random'] = T
rnd(120)
def oldq(v):
    for p in (0, 1): rfw(p, 0x768, 0xff800000, 0x80000000)
    for c in CS:
        for o, g_, x in ((0x108, 0x3f000000, (v & 63) << 24), (0x150, 0x8070f000, 0x80000000), (0xd0, 0x0f000000, 0), (0xc4, 0x00f7f703, 3)): op(c + o, g_, x)
for m in (6340, 5835):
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
