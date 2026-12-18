# mt-wifi-sdr evidence (FINDINGS "Gain at the dual tap"). Through the driver, chain 2 (SEL0 0x0e, 40 MS/s
# each), then chain 0 (tap 4) for reference: 1 s per gain setting; per chain the noise floor (10th pct of
# 1 us blocks), the 99.99th pct and max |I|,|Q|, and the share of samples at |I| or |Q| >= 8000 (14-bit,
# full scale 8191). usage: python3 -I gain_dual.py MHZ
import fcntl, os, struct, sys, time
import numpy as np
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
F = int(sys.argv[1])


def cap(fd, secs=1.0):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, F))
    b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2:
            b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20):
        pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')


def stats(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = i.astype(np.float64) ** 2 + q.astype(np.float64) ** 2
    x = p[:len(p) // 40 * 40].reshape(-1, 40).mean(1)
    a = np.maximum(np.abs(i), np.abs(q))
    hi = np.count_nonzero(w & 0xc000c000) / len(w) * 100
    return (f'floor {10 * np.log10(np.percentile(x, 10) + 1e-3):5.1f} dB, p99.99 |x| '
            f'{np.percentile(a, 99.99):6.0f}, max {a.max():5d}, >=8000 {np.count_nonzero(a >= 8000) / len(a) * 100:7.4f} %, '
            f'top bits {hi:4.1f} %')


fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
for chain in (2, 0):
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', chain))
    for lna, lpf, dig in ((4, 4, -12), (4, 4, 0), (4, 4, 12), (4, 4, 24), (0, 4, 12), (2, 4, 12), (4, 0, 12),
                          (4, 9, 12)):
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, lna, lpf, dig))
        w = cap(fd)
        tag = f'{F} chain {chain} lna {lna} lpf {lpf} dig {dig:+3d}'
        if chain == 2:
            for j in (0, 1):
                print(f'{tag} [{j}]: {stats(w[j::2])}', flush=True)
        else:
            print(f'{tag}    : {stats(w)}', flush=True)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
os.close(fd)
