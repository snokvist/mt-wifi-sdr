# mt-wifi-sdr evidence: the noise hump around the centre at 160 MS/s. Receive only.   sudo python3 -I hump.py OUT.npz
# Level around the centre (0.5-12 MHz off) against the shoulders (25-60 MHz off; 25-36 at 80 MS/s, 14-17 against 0.5-5 at 40), median over blocks, so bursts don't count.
import fcntl, mmap, os, random, struct, sys, time
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open(D + 'phy', os.O_RDWR); rf = os.open(D + 'rf', os.O_RDWR); buf = mmap.mmap(-1, 8 << 20); A = np.frombuffer(buf, '<u4'); WIN = np.hanning(2048); OUT = {}
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def rfr(p, r, v=None): os.write(rf, (f'{p:x} {r:x}' + ('' if v is None else f' {v:x}')).encode()); return int(os.pread(rf, 32, 0).split()[1], 16)
def start(rate, mhz): fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, mhz))
def stop(): fcntl.ioctl(fd, 0x5302)
def chain(c): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c))
def gain(l, p, d=0): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 1, l, p, d))
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def psd(rate, blocks=1600, skip=0.03):
    n = 0; t = int(skip * rate * 1e6 / 2048 * (0.58 if rate == 160 else 1)); P = []
    while n < t: n += os.readv(fd, [buf]) // 8192
    n = 0
    while n < blocks:
        k = os.readv(fd, [buf]) // 8192; z = cx(A[:k * 2048].copy()).reshape(-1, 2048); n += k
        for j in range(0, len(z), 256): y = z[j:j + 256]; P.append((np.abs(np.fft.fft((y - y.mean(1, keepdims=True)) * WIN, axis=1)) ** 2).astype('f4'))
    P = np.concatenate(P); return np.fft.fftshift(np.median(P, 0)) / np.log(2) / (WIN ** 2).sum() / 2048 / 8192 ** 2 / 2
def show(name, p, rate):
    f = np.abs((np.arange(2048) - 1024) * rate / 2048); c, s = {160: ((.5, 12), (25, 60)), 80: ((.5, 12), (25, 36)), 40: ((.5, 5), (14, 17))}[rate]; d = lambda r: 10 * np.log10(np.median(p[(f >= r[0]) & (f <= r[1])]) * 2048 / rate + 1e-30)  # per MHz
    a, b = d(c), d(s); OUT[name] = p; print(f'{name:46s} centre {a:7.2f}  shoulder {b:7.2f} dBFS/MHz  hump {a - b:+5.2f} dB', flush=True); return a - b
def cap(name, rate, mhz): start(rate, mhz); p = psd(rate); stop(); return show(name, p, rate)
EX = [(0x83080054, 0x00260000), (0x83080058, 0x0014008f), (0x8308005c, 6), (0x8308102c, 0xffff0000), (0x83081040, 0x3a0a5110), (0x830810c0, 0xfcfc), (0x830810c4, 0xfda0), (0x830810c8, 0xd7dabada), (0x830810cc, 0xe1f4), (0x830810d0, 0x90), (0x830810d4, 6)]
gain(3, 0); chain(0); cap('warm up', 80, 5190); OFF = [op(a) for a, _ in EX]
print('# 1 map, LNA 3, LPF 0')
for m in (2450, 5190, 5250, 5500, 5775, 5965, 6015, 6185, 6345, 6420):
    for c in (0, 1):
        chain(c)
        for r in (80, 160) + ((40,) if m in (5250, 6185) else ()): cap(f'map {m} chain{c} {r}', r, m)
chain(0); print('# 2 gain at 6185 and 5250, 160 MS/s')
for m in (6185, 5250):
    for l, p in ((0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (3, 4), (3, 8), (4, 8)): gain(l, p); cap(f'gain {m} lna{l} lpf{p}', 160, m)
gain(3, 0); print('# 3 the eleven words, 160 MS/s: value when wide / before')
start(160, 6185); stop(); now = [op(a) for a, _ in EX]
for (a, w), o, n in zip(EX, OFF, now): print(f'  {a:08x} wide {w:08x} before {o:08x} reads {n:08x}{"" if n == w else "  (differs)"}{"  same in both" if w == o else ""}')
def words(on): [op(a, 0xffffffff, w if k in on else o) for k, ((a, w), o) in enumerate(zip(EX, OFF))]
ALL = set(range(11)); sets = [('all wide', ALL), ('none', set())] + [(f'without {EX[k][0]:08x}', ALL - {k}) for k in range(11)] + [(f'only {EX[k][0]:08x}', {k}) for k in range(11)]
for m in (6185, 5250):
    for rep in (0, 1):
        o = sets[:]; random.Random(rep).shuffle(o)
        for n, on in [sets[0]] + o: words(on); cap(f'word {m} {n} r{rep}', 160, m)
words(ALL); print('# 4 analog filter 0x160[31:30] at 160 MS/s, changed while streaming, and the digital width 0x83081000[27:24]')
for m in (6185, 5250):
    for w in (3, 2, 1, 0, 3):
        start(160, m); v = [rfr(p, 0x160) for p in (0, 1)]
        for p in (0, 1): rfr(p, 0x160, v[p] & 0x3fffffff | w << 30)
        p = psd(160); stop(); show(f'analog {m} width{w}', p, 160)
np.savez_compressed(sys.argv[1], **{k.replace(' ', '_'): v.astype('f4') for k, v in OUT.items()})
