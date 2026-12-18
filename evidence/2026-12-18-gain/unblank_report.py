# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). With the driver's +0x124 = 0: bench_compare's report for
# chain 0 (tap 4), chain 1 (tap 5) and both (SEL0 0x0e), 3 s each, 2 rounds, manual gain 4,4,12.
# usage: python3 -I unblank_report.py MHZ
import fcntl, os, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../tools'))
from bench_compare import report                                          # noqa: E402
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
F = int(sys.argv[1])
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))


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


def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192


for r in range(2):
    for ch in (0, 1, 2):
        fcntl.ioctl(fd, CHAIN, struct.pack('<I', ch))
        w = cap()
        parts = [(f'tap {4 + ch}       ', w)] if ch < 2 else [(f'dual chain {j}', w[j::2]) for j in (0, 1)]
        for name, x in parts:
            report(f'{F} r{r} {name}', iq(x), int((x == 0).sum()), 40e6)
        sys.stdout.flush()
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
os.close(fd)
