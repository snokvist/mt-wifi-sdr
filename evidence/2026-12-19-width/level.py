# mt-wifi-sdr evidence: is a level 16 dB up a burst of traffic or a wrong state? Receive only.   sudo python3 -I level.py ROUNDS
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

W = {40: 1, 80: 2, 160: 3}; bad = 0; tune = lambda m: fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', m * 1000000))
def width(): return [rfr(p, 0x160) >> 30 for p in (0, 1)]
def sm(p): return 10 * np.log10(p.reshape(32, 64).mean(1) + 1e-30)
def check(name, ok):
    global bad
    bad += not ok; print(f'  {"ok  " if ok else "FAIL"} {name}', flush=True)

def blocks(rate, n=2400):            # power of each 2048-sample block (25 us at 80 MS/s)
    for _ in range(40): os.readv(fd, [buf])
    P = []
    while sum(map(len, P)) < n: k = os.readv(fd, [buf]) // 8192; z = cx(A[:k * 2048].copy()).reshape(-1, 2048); z = z - z.mean(1, keepdims=True); P.append((np.abs(z) ** 2).mean(1))
    return 10 * np.log10(np.concatenate(P) / 8192 ** 2 / 2 + 1e-12)
def state(c): return ' '.join(f'{op(0x83000000 + (c << 16) + o):08x}' for o in (0xc4, 0x108, 0x150, 0xd0, 0xd4, 0x124)) + ' clamp ' + ' '.join(f'{rfr(p, 0x768):08x}' for p in (0, 1)) + ' width ' + str(width())
gain(3, 0); seen = {0: set(), 1: set()}
for k in range(int(sys.argv[1])):
    chain(0); start(160, 2484); tune(6185); tune(6015); stop(); tune(5190); start(80, 5190); stop()      # what came before the odd level
    for c in (0, 1):
        chain(c); T = []
        for m in (5250, 5250, 5250, 5500, 5250): start(80, m); b = blocks(80); stop(); T.append(f'{m}: ' + '/'.join(f'{np.percentile(b, q):.1f}' for q in (5, 50, 95)))
        seen[c].add(state(c)); print(f'{k} chain {c}  5/50/95 % of the blocks  ' + '  '.join(T), flush=True)
for c in (0, 1): print(f'chain {c} registers seen:', *sorted(seen[c]), sep='\n  ')
