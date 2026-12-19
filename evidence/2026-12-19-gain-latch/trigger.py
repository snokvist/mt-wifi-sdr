# mt-wifi-sdr evidence: how often does a GAIN call miss the digital gain, and what makes it stick? Receive only.
# Can steps of the analog gain (A-die 0x768 clamps) trigger the gain update that puts the digital gain, and the closing of the updates, in force?
# For the driver without any fix (55f0557).      sudo python3 -I trigger.py OUT.json PART1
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
PAIRS = ((8, 0), (0, 4), ('auto', 0)); FREQ = (6340, 5835)
def runs(w): e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); return int(((e[1::2] - e[::2]) >= 8).sum())
def clamp(l, p):
    for c in (0, 1): rfw(c, 0x768, 0xff800000, 0x80000000 | l << 27 | p << 23)
PAT = {'no steps': None, 'LNA 0/4': ((4, 0), (0, 0)), 'LPF 0/8': ((0, 8), (0, 0)), 'LNA 0/4 and LPF 0/8': ((4, 8), (0, 0))}
BIG = PAT['LNA 0/4 and LPF 0/8']
def steps(n, hold=.001, pat=BIG):
    for _ in range(n):
        for x in pat: clamp(*x); time.sleep(hold)
def opened(): op(GATE, F, F)
def close(): op(GATE, F, 0)
def profile(m, t=1.0, pat=None):         # zero runs per 0.25 s; pat: a step every 10 ms during the stream
    chain(0); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0; P = [0] * int(4 * t); k = 0; nxt = time.monotonic()
    while n < 19531 * t:
        if pat and time.monotonic() >= nxt: clamp(*pat[k % 2]); k += 1; nxt += .01
        b = os.readv(fd, [buf]) // 8192; P[min(len(P) - 1, n * 4 // 19531)] += runs(A[:b * 2048]); n += b
    fcntl.ioctl(fd, 0x5302); clamp(0, 0); return P, k
gain(0, 0)
if sys.argv[2] == '1':
    R['A'] = []; print('  A: updates let through, zero runs per 0.25 s (chain 0), LNA 0 / LPF 0 with steps during the stream')
    for m in (6340, 5835, 6420):
        for nm, pat in PAT.items(): opened(); steps(3); r = [profile(m, 1, pat) for _ in range(2)]; R['A'].append([m, nm, r]); print(f'    {m} {nm:22s} {r[0][0]} {r[1][0]}  in {r[0][1]} steps', flush=True)
    R['B'] = []; print('  B: closed, then steps; zero runs per 0.25 s afterwards')
    V = {'closed': lambda: close(), 'closed, 1 step pair': lambda: (close(), steps(1)), 'closed, 3': lambda: (close(), steps(3)), 'closed, 10': lambda: (close(), steps(10)), 'closed, 30': lambda: (close(), steps(30))}
    for m in (5250, 2437, 6340):
        for _ in range(3):
            for nm in random.sample(list(V), len(V)):
                stream(m, 50); opened(); steps(10); V[nm](); gain(3, 0); R['B'].append([m, nm, profile(m)[0]]); gain(0, 0)
        for nm in V: print(f'    {m} {nm:22s} ' + '  '.join(str(p) for a, b, p in R['B'] if a == m and b == nm), flush=True)
C = {'present': lambda v: gain(0, 0, v), 'steps 3, closed': lambda v: (gain(0, 0, v), steps(3)), 'steps 10, closed': lambda v: (gain(0, 0, v), steps(10)), 'open, steps 1': lambda v: (gain(0, 0, v), opened(), steps(1), close()),
     'open, steps 3': lambda v: (gain(0, 0, v), opened(), steps(3), close()), 'open, steps 10': lambda v: (gain(0, 0, v), opened(), steps(10), close()), 'open, steps 10, close, steps 10': lambda v: (gain(0, 0, v), opened(), steps(10), close(), steps(10))}
def level(m, want): return [min((quick(c, m) for _ in range(1)), key=lambda q: q[0]) for c in (0, 1)]
def judge(m, ref, a, b):
    res = []; r = 0
    for c in (0, 1):
        v = 2
        for k in range(6):
            x, z, _ = quick(c, m); d = x - ref[c] - b; r += z if c == 0 and k == 0 else 0
            if abs(d) < .6: v = 0; break
            if abs(d - (oldof(a, c) - b)) < .6: v = 1; break
        res.append(v)
    return res + [r]
def prep(m, ref, a):
    for _ in range(4):
        gain(0, 0, 0 if a == 'auto' else a); opened(); steps(10); close(); steps(10)
        if a == 'auto': gain(0, 0, 0, 0); time.sleep(.01); return True
        if judge(m, ref, 99, a)[:2] == [0, 0]: return True
    return False
REFQ = {}
for m in FREQ: gain(0, 0, 0); opened(); steps(20); close(); steps(20); REFQ[m] = [float(np.median([quick(c, m)[0] for _ in range(7)])) for c in (0, 1)]
R['ref'] = REFQ; print('  normal level at LNA 0:', {m: [round(x, 1) for x in v] for m, v in REFQ.items()}, flush=True)
def compare(names, m, rounds):
    T = {n: [] for n in names}; skip = 0
    for _ in range(rounds):
        for n in random.sample(names, len(names)):
            for a, b in PAIRS:
                if not prep(m, REFQ[m], a): skip += 1; continue
                C[n](b); T[n].append(judge(m, REFQ[m], a, b))
    for n, t in T.items(): print(f'    {m} {n:32s} old gain kept ch0 {sum(x[0] == 1 for x in t):3d} ch1 {sum(x[1] == 1 for x in t):3d}  unclear {sum(x[0] == 2 for x in t)}/{sum(x[1] == 2 for x in t)}  of {len(t)}   zero runs per capture {sum(x[2] for x in t) / max(1, len(t)):.2f}', flush=True)
    R[f'C {m} {rounds}'] = T; print(f'    start value not in force: {skip}', flush=True); return sum(x[0] == 1 or x[1] == 1 for x in T.get('present', []))
if compare(['present'], 6340, 20) < 2: json.dump(R, open(sys.argv[1], 'w')); sys.exit(0)
for m in FREQ: compare(list(C), m, 25)
json.dump(R, open(sys.argv[1], 'w')); sys.exit(10)
