# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). Part 1: CSD +0x124 [27:24] values 0..15 on chain 0
# (0.3 s each, zero runs). Part 2: stock against candidate fixes, alternating 3 s captures on chain CH (tap 4
# or 5; the fix written to that chain's CSD), bench_compare's report plus zero runs per second.
# usage: python3 -I unblank_check.py MHZ RATE CH [CSDCHAIN]  (CSDCHAIN: whose CSD gets the fix, default CH)
import fcntl, os, signal, struct, sys
import numpy as np
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here); sys.path.insert(0, os.path.join(here, '../2026-12-18-dual')); sys.path.insert(0, os.path.join(here, '../../tools'))
import lane_scan as L                                                     # noqa: E402
from bench_compare import report                                          # noqa: E402
from blank_scan import stats                                              # noqa: E402
F, RATE, CH = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
L.FREQ = F
CSD = 0x83000000 + ((int(sys.argv[4]) if len(sys.argv) > 4 else CH) << 16)
FIXES = {'124=0xe': [(0x124, 0x0f000000, 0x0e000000)], '124=0x0': [(0x124, 0x0f000000, 0)],
         '11c b4': [(0x11c, 1 << 4, 1 << 4)], '11c b19': [(0x11c, 1 << 19, 1 << 19)],
         '11c b24': [(0x11c, 1 << 24, 1 << 24)]}


def runs(w):
    z = np.concatenate(([0], (w == 0).astype(np.int8), [0]))
    d = np.diff(z)
    s, e = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    return int(np.count_nonzero(e - s >= 8))


def cap(fd, secs):
    fcntl.ioctl(fd, L.START, struct.pack('<II', RATE, F))
    b = bytearray()
    import time
    t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2:
            b += r
    fcntl.ioctl(fd, L.STOP)
    while os.read(fd, 4 << 20):
        pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')


def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192


signal.signal(signal.SIGALRM, L.on_alarm)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, 0x40045306, struct.pack('<I', CH))
fcntl.ioctl(fd, L.START, struct.pack('<II', RATE, F)); fcntl.ioctl(fd, L.STOP)
fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
keep = {o: L.phy(CSD + o) for o in (0x11c, 0x124)}
print(f'chain {CH}, CSD {CSD:08x} stock: +0x11c {keep[0x11c]:08x} +0x124 {keep[0x124]:08x}', flush=True)
try:
    if CH == 0 and F == 2437 and RATE == 40:
        for v in range(16):
            L.phy(CSD + 0x124, 0x0f000000, v << 24)
            r = stats(cap(fd, 0.3))
            print(f'+0x124 [27:24] = {v:2d}: runs {r[0]:6.0f}/s floor {r[1]:5.1f} busy {r[2]:4.1f} %', flush=True)
        L.phy(CSD + 0x124, 0xffffffff, keep[0x124])
    for rnd in range(2):
        for name, ws in [('stock', [])] + list(FIXES.items()):
            for o, m, v in ws:
                L.phy(CSD + o, m, v)
            w = cap(fd, 3.0)
            for o in keep:
                L.phy(CSD + o, 0xffffffff, keep[o])
            report(f'{F} {RATE} ch{CH} r{rnd} {name:8s} runs {runs(w) / (len(w) / (RATE * 1e6)):5.0f}/s', iq(w),
                   int((w == 0).sum()), RATE * 1e6)
            sys.stdout.flush()
finally:
    for o, v in keep.items():
        L.phy(CSD + o, 0xffffffff, v)
    print('restored', ' '.join(f'{CSD + o:08x}={L.phy(CSD + o):08x}' for o in keep), flush=True)
    fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0))
    os.close(fd)
