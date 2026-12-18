# mt-wifi-sdr evidence (FINDINGS "Gain at the dual tap"). Chain 2 (both chains, 40 MS/s each): LNA 4, 3,
# 2 at LPF 4, 3 s each, alternating, 3 rounds; bench_compare's report per chain plus the share of samples
# at full scale. Does a lower LNA lose SNR, or only gain headroom? usage: python3 -I lna_snr.py MHZ
import fcntl, os, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../tools'))
from bench_compare import report                                          # noqa: E402
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
F = int(sys.argv[1])
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)


def cap(secs=3.0):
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


fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2))
for r in range(3):
    for lna in (4, 3, 2):
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, lna, 4, 0))
        w = cap()
        for j in (0, 1):
            v = w[j::2]
            i = (((v >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
            q = ((v & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
            fs = np.count_nonzero(np.maximum(np.abs(i), np.abs(q)) >= 8000) / len(v) * 100
            report(f'{F} r{r} lna {lna} chain {j} fullscale {fs:6.4f} %', (i + 1j * q).astype(np.complex64) / 8192,
                   int((v == 0).sum()), 40e6)
        sys.stdout.flush()
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
os.close(fd)
