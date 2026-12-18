# mt-wifi-sdr evidence (FINDINGS "Two chains at once"): MT7921_SDR_CHAIN 2 through the driver.
# 60 s at 40 MS/s per chain (driver counters), chain identity by LNA (chain 0 to LNA 0 by GAIN, chain 1's
# +0xc4 put back), zero runs, 320 refused, 80 per chain gapped.
import fcntl, os, struct, sys, time
import numpy as np
START, STOP, INFO, GAIN, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40045306
P = '/sys/kernel/debug/mt7921_sdr/phy'
def phy(a, c=0, s=0):
    open(P, 'w').write(f'{a:x} {c:x} {s:x}'); return int(open(P).read().split()[1], 16)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def run(rate, mhz, secs, keep=0.0):
    fcntl.ioctl(fd, START, struct.pack('<II', rate, mhz)); b = bytearray(); t0 = time.monotonic(); n = 0
    while time.monotonic() - t0 < secs:
        r = os.read(fd, 4 << 20); n += len(r)
        if len(b) < keep * rate * 8e6: b += r
    dt = time.monotonic() - t0
    info = struct.unpack_from('<QQQIIIIIII', fcntl.ioctl(fd, INFO, bytes(56)))
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4'), n / dt, info
def fl(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (i.astype(float) ** 2 + q.astype(float) ** 2); p = p[:len(p) // 40 * 40].reshape(-1, 40).mean(1)
    return 10 * np.log10(np.percentile(p, 10))
def zruns(w):
    z = np.diff(np.concatenate(([0], (w == 0).astype(np.int8), [0]))); L = np.flatnonzero(z == -1) - np.flatnonzero(z == 1)
    return int((L >= 8).sum())
fcntl.ioctl(fd, START, struct.pack('<II', 40, 2437)); fcntl.ioctl(fd, STOP)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2))
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
w, bps, info = run(40, 2437, 60, keep=1.0)
print(f'chain 2, 40 MS/s each, 60 s: {bps / 1e6:.1f} MB/s, drops {info[2]}, seq gaps {info[3]}, device gaps {info[4]}, '
      f'INFO.rate {info[7]} chain {info[9]}; 1 s: zero runs >= 8 words: chain 0 {zruns(w[0::2])}, chain 1 {zruns(w[1::2])}')
print(f'  floors LNA 4: chain 0 {fl(w[0::2]):.1f}, chain 1 {fl(w[1::2]):.1f}')
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12)); hi = phy(0x830000c4)
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 0, 4, 12)); phy(0x830100c4, 0xffffffff, hi)
w, _, _ = run(40, 2437, 0.5, keep=0.4)
print(f'  floors chain 0 LNA 0, chain 1 LNA 4: chain 0 {fl(w[0::2]):.1f}, chain 1 {fl(w[1::2]):.1f}')
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
w, bps, info = run(80, 5210, 5)
print(f'chain 2, 80 MS/s each, 5 s: {bps / 1e6:.1f} MB/s (of 640: gapped), device gaps {info[4]}')
try:
    fcntl.ioctl(fd, START, struct.pack('<II', 320, 5500)); print('320: started (unexpected)'); fcntl.ioctl(fd, STOP)
except OSError as e:
    print('chain 2 at 320:', e)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
w, bps, info = run(40, 2437, 1, keep=1.0)
print(f'back to chain 0: {bps / 1e6:.1f} MB/s, INFO.chain {info[9]}, zero runs {zruns(w)}')
os.close(fd)
