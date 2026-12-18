# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Alternates domain-1 tap 4 (chain 0, 40 MS/s) and
# domain-0 SEL 0x0e RATE0 2 (both chains, 40 MS/s each, 80 Mw/s), 3 s each, 3 rounds; bench_compare's report
# for each stream. usage: python3 -I dual_vs_tap4.py MHZ
import fcntl, os, signal, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../tools'))
import lane_scan as L                                                     # noqa: E402
from bench_compare import report                                          # noqa: E402
F = int(sys.argv[1]); B = 0x830ad400
def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def cap(secs=3.0):
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, F)); b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += r
    fcntl.ioctl(fd, L.STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')
fcntl.ioctl(fd, L.START, struct.pack('<II', 40, F)); fcntl.ioctl(fd, L.STOP)
fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
keep = {o: L.phy(B + o) for o in (0x40, 0x48)}
try:
    for r in range(3):
        L.phy(B + 0x40, 0xffffffff, keep[0x40]); L.phy(B + 0x48, 0x0fffffff, keep[0x48])
        w = cap(); report(f'{F} round {r} tap 4         ', iq(w), int((w == 0).sum()), 40e6)
        L.phy(B + 0x40, 0xff, 0x11); L.phy(B + 0x48, 0x0fffffff, 0x002e000e)
        w = cap()
        for j in (0, 1):
            report(f'{F} round {r} 0x0e chain {j}  ', iq(w[j::2]), int((w[j::2] == 0).sum()), 40e6)
        sys.stdout.flush()
finally:
    for o, v in keep.items():
        L.phy(B + o, 0xffffffff, v)
    os.close(fd)
