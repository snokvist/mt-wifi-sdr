# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). With chain 0 CSD +0x124 [27:24] = 0 (no zero runs, chain 1's
# gain frozen): (A) chain 1 through the A-die clamp on port 0 0x768 (as port 1's drives chain 0); (B) open the
# field (0xf), apply GAIN, close it again at once or after a delay. Dual-tap floors; tap 4/5 runs for B.
# usage: python3 -I chain1_gain.py MHZ
import fcntl, os, struct, sys, time
import numpy as np
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
P, RF = '/sys/kernel/debug/mt7921_sdr/phy', '/sys/kernel/debug/mt7921_sdr/rf'
F = int(sys.argv[1])
def phy(a, c=0, s=0):
    open(P, 'w').write(f'{a:x} {c:x} {s:x}'); return int(open(P).read().split()[1], 16)
def rf(p, r, v=None):
    open(RF, 'w').write(f'{p} {r:x}' + ('' if v is None else f' {v:x}')); return int(open(RF).read().split()[1], 16)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def cap(ch=2, secs=0.5):
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', ch))
    fcntl.ioctl(fd, START, struct.pack('<II', 40, F)); b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')
def fl(v):
    i = (((v >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((v & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (i.astype(float) ** 2 + q.astype(float) ** 2)[:len(v) // 40 * 40].reshape(-1, 40).mean(1)
    return 10 * np.log10(np.percentile(p, 10) + 1e-3)
def runs(w):
    z = np.concatenate(([0], (w == 0).astype(np.int8), [0])); d = np.diff(z)
    return np.count_nonzero(np.flatnonzero(d == -1) - np.flatnonzero(d == 1) >= 8) / (len(w) / 40e6)
def floors(tag):
    w = cap(); w = cap()
    print(f'{F} {tag}: floor chain 0 {fl(w[0::2]):5.1f}, chain 1 {fl(w[1::2]):5.1f}', flush=True)
k124, k768 = phy(0x83000124), rf(0, 0x768)
try:
    print(f'start: +0x124 {k124:08x}, port 0 0x768 {k768:08x}, port 1 0x768 {rf(1, 0x768):08x}')
    for lna in (4, 0, 4):
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, lna, 4, 12))
        floors(f'GAIN LNA {lna}, field 0                  ')
        rf(0, 0x768, 0x80000000 | lna << 27 | 4 << 23)
        floors(f'GAIN LNA {lna} + port 0 0x768 {rf(0, 0x768):08x}')
        rf(0, 0x768, k768)
    for delay in (0, 0.05, 0.5):
        for lna in (0, 4):
            phy(0x83000124, 0x0f000000, 0x0f000000)
            fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, lna, 4, 12))
            time.sleep(delay)
            phy(0x83000124, 0x0f000000, 0)
            floors(f'field 0xf, GAIN LNA {lna}, {delay * 1e3:3.0f} ms, field 0')
            print(f'    runs tap 4 {runs(cap(0)):.0f}/s, tap 5 {runs(cap(1)):.0f}/s', flush=True)
finally:
    phy(0x83000124, 0xffffffff, k124); rf(0, 0x768, k768)
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    print('restored', hex(phy(0x83000124)), hex(rf(0, 0x768)))
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); os.close(fd)
