# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). With the driver writing chain 0 CSD +0x124 [27:24] = 0
# at bring-up: stream CHAIN at RATE for SECS at MHZ (manual gain 4,4,12), count zero runs (>= 8 words, per
# 4 MiB read; per chain for chain 2) and report the driver's counters.
# usage: python3 -I unblank_60s.py MHZ RATE CHAIN SECS
import fcntl, os, struct, sys, time
import numpy as np
START, STOP, INFO, GAIN, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40045306
F, RATE, CH, SECS = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])


def runs(w):
    z = np.concatenate(([0], (w == 0).astype(np.int8), [0]))
    d = np.diff(z)
    return int(np.count_nonzero(np.flatnonzero(d == -1) - np.flatnonzero(d == 1) >= 8))


fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', CH))
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
fcntl.ioctl(fd, START, struct.pack('<II', RATE, F))
n = total = 0
r = [0, 0]
t0 = time.monotonic()
while time.monotonic() - t0 < SECS:
    b = os.read(fd, 4 << 20)
    total += len(b)
    w = np.frombuffer(b[:len(b) // 8 * 8], '<u4')
    if CH == 2:
        r[0] += runs(w[0::2]); r[1] += runs(w[1::2])
    else:
        r[0] += runs(w)
dt = time.monotonic() - t0
info = struct.unpack_from('<QQQIIIIIII', fcntl.ioctl(fd, INFO, bytes(56)))
fcntl.ioctl(fd, STOP)
while os.read(fd, 4 << 20):
    pass
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
os.close(fd)
print(f'{F} MHz {RATE} MS/s chain {info[9]} {dt:.1f} s: {total / dt / 1e6:.1f} MB/s, drops {info[2]}, seq gaps '
      f'{info[3]}, device gaps {info[4]}, bad len {info[5]}, zero runs >= 8 words ' +
      (f'{r[0]} / {r[1]} (chain 0 / 1)' if CH == 2 else f'{r[0]} ({r[0] / dt:.1f}/s)'), flush=True)
