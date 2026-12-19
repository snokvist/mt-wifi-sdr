# mt-wifi-sdr evidence: is the analog filter as wide as the rate asks, also on the first start in another band? Receive only.   sudo python3 -I width.py OUT.npz
# Level around the centre (0.5-12 MHz off) against the shoulders (25-60 MHz off; 25-36 at 80 MS/s, 14-17 against 0.5-5 at 40), median over blocks, so bursts don't count.
import fcntl, mmap, os, random, re, struct, sys, time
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
gain(3, 0); chain(0); start(80, 5190); psd(80, 400); stop()
for c in (0, 1):
    chain(c); cur = 5190
    for m in (6185, 5250, 2484, 6185, 2484, 5250):
        for rate in (40, 80, 160):
            if cur == m: start(40, {6185: 5190, 5250: 2484, 2484: 6185}[m]); stop()       # leave the band first
            start(rate, m); a = width(); pa = psd(rate); stop(); cur = m; start(rate, m); b = width(); pb = psd(rate); stop(); d = (sm(pa) - sm(pb))[2:30]; lv = np.median(d); d = d - lv; k = np.argmax(np.abs(d)); OUT[f'{m}_c{c}_{rate}_first'] = pa; OUT[f'{m}_c{c}_{rate}_next'] = pb
            check(f'{m} MHz chain {c} {rate:3d} MS/s: filter code {a}, next start {b} (want {W[rate]}); shape differs by at most {d[k]:+.1f} dB, level by {lv:+.1f} dB', a == b == [W[rate]] * 2 and (m < 3000 or abs(d[k]) < 1.5))
for rate in (40, 80): chain(2); start(40, 2484); stop(); start(rate, 5250); check(f'both chains, {rate} MS/s: {width()}', width() == [W[rate]] * 2); stop()
chain(0); start(160, 2484); tune(6185); check(f'TUNE to another band while streaming: {width()}', width() == [3, 3]); tune(6015); check(f'TUNE within the band: {width()}', width() == [3, 3]); stop(); tune(5190); start(80, 5190); check(f'TUNE, then START: {width()}', width() == [2, 2]); stop()
print('# level at 5250 MHz, 80 MS/s: ten starts a chain, twice; 5/50/95 % of the 25 us blocks, dB')
REG = sorted({(int(a), int(b, 16)) for a, b in re.findall(r'\{ ([01]), (0x[0-9a-f]+),? ', open(os.environ['TABLES']).read())} | {(p, 0x768) for p in (0, 1)})
def blocks(rate, n=1600):
    for _ in range(40): os.readv(fd, [buf])
    P = []
    while sum(map(len, P)) < n: k = os.readv(fd, [buf]) // 8192; z = cx(A[:k * 2048].copy()).reshape(-1, 2048); z = z - z.mean(1, keepdims=True); P.append((np.abs(z) ** 2).mean(1))
    return 10 * np.log10(np.concatenate(P) / 8192 ** 2 / 2 + 1e-12)
for rnd in (0, 1):
    for c in (0, 1):
        chain(c); L = []; B = []
        for k in range(10):
            start(80, 5250); p = psd(80, 800); b = blocks(80); stop(); L.append(np.median(sm(p))); B.append('/'.join(f'{np.percentile(b, q):.0f}' for q in (5, 50, 95))); OUT[f'lv_r{rnd}_c{c}_{k}'] = p
        OUT[f'phy_r{rnd}_c{c}'] = np.array([op(0x83000000 + (x << 16) + o) for x in (0, 1) for o in (0xc4, 0x108, 0x150, 0xd0, 0xd4, 0x124, 0x16c)], 'u4'); OUT[f'rf_r{rnd}_c{c}'] = np.array([rfr(*x) for x in REG], 'u4')
        print(f'  round {rnd} chain {c}: ' + ' '.join(f'{x:.1f}' for x in L) + f'  spread {max(L) - min(L):.1f} dB;  ' + ' '.join(B), flush=True)
OUT['rf_addr'] = np.array([p << 16 | a for p, a in REG], 'u4')
chain(0); start(320, 5250); n = sum(os.readv(fd, [buf]) for _ in range(20)); check(f'320 MS/s: {width()}, {n >> 20} MiB read', width() == [3, 3] and n > 0); stop(); start(80, 5250); check(f'back to 80 MS/s: {width()}', width() == [2, 2]); stop()
np.savez_compressed(sys.argv[1], **{k: v if v.dtype == np.uint32 else v.astype('f4') for k, v in OUT.items()}); print('FAILED' if bad else 'PASS', bad); sys.exit(bad > 0)
