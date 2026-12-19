# mt-wifi-sdr evidence: how often does a GAIN call miss the digital gain, and what makes it stick? Receive only.
# One SDR session: is it prone to missing the digital gain? If so: which changes are missed, and which way of setting it never misses. A miss is a level that fits the old
# gain within 0.5 dB; a level that fits neither (traffic at 5500 MHz) is measured again, up to 6 times;
# with the zero runs in the 25 ms after START. Exit code 10: prone.      sudo python3 -I hunt.py OUT.json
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
def sure(a):                             # a start value that is really in force
    if a == 'auto': gain(3, 0, 0); gate(.02); gain(3, 0, 0, 0); time.sleep(.01); return True
    gain(3, 0, a); gate(.02); return meas(99, a)[:2] == [0, 0]
PAIRS = ((8, 0), (0, 4), ('auto', 0))
n = [0, 0]; u = 0
for _ in range(16):
    for a, b in PAIRS:
        if not sure(a): u += 1; continue
        gain(3, 0, b); m = meas(a, b); n = [n[c] + (m[c] == 1) for c in (0, 1)]; u += 2 in m[:2]
R['prone'] = [n, u]; print(f'  old gain kept {n[0]} / {n[1]} of 48, unclear {u}', flush=True)
if sum(n) < 2: json.dump(R, open(sys.argv[1], 'w')); sys.exit(0)
def far(x): return lambda v: (gain(3, 0, x), gain(3, 0, v))
def frc(v): [op(c + 0xc4, 3, 0) for c in CS]; time.sleep(.002); digital(v); [op(c + 0xc4, 3, 3) for c in CS]
def frc2(v): gain(3, 0, v); [op(c + 0xc4, 3, 0) for c in CS]; time.sleep(.002); [op(c + 0xc4, 3, 3) for c in CS]
def lna(v): gain(0, 0, v); gain(3, 0, v)
def bit150(v): gain(3, 0, v); [op(c + 0x150, 1 << 31, 0) for c in CS]; [op(c + 0x150, 1 << 31, 1 << 31) for c in CS]
def gate1(v): gain(3, 0, v); op(GATE + 0x10000, F, 0); time.sleep(.005); op(GATE + 0x10000, F, F)
def g(t): return lambda v: (gain(3, 0, v), gate(t))
W = {'present': lambda v: gain(3, 0, v), 'gate 0': g(0), 'gate 1 ms': g(.001), 'gate 5 ms': g(.005), 'gate 20 ms': g(.02), 'chain 1 gate, 5 ms': gate1, 'force off, value, force on': frc, 'value, force off and on': frc2,
     'through -32': far(-32), 'through 31': far(31), 'through LNA 0': lna, '0x150 force off and on': bit150}
def trial(names, at, rounds):
    T = {w: [] for w in names}; skip = 0
    for _ in range(rounds):
        for w in random.sample(names, len(names)):
            for a, b in PAIRS:
                if not sure(a): skip += 1; continue
                if at != 5500: stream(at, 200)
                W[w](b); T[w].append([str(a), b, *meas(a, b)])
    for w, t in T.items():
        f = lambda c, v: sum(x[2 + c] == v for x in t); print(f'  set at {at}, {w:28s} old gain kept ch0 {f(0, 1):3d}  ch1 {f(1, 1):3d}  unclear {f(0, 2)}/{f(1, 2)}  of {len(t)}   zero runs per capture {sum(x[4] for x in t) / max(1, len(t)):.2f} / {sum(x[5] for x in t) / max(1, len(t)):.2f}', flush=True)
    print(f'  start value not in force, trial left out: {skip}', flush=True); R[f'at {at}'] = T
trial(list(W), 5500, 15); trial(['present', 'gate 5 ms', 'gate 20 ms', 'through -32'], 2437, 12)
json.dump(R, open(sys.argv[1], 'w')); sys.exit(10)
