# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). Chain 0 CSD +0x124 [27:24] (bring-up writes 0): for
# each value, zero runs on tap 4 and tap 5 (second of two 0.5 s captures, the field acts with a delay) and both
# chains' floors at LNA 4 and LNA 0 on the dual tap. Does the field also gate chain 1's forced gain?
# usage: python3 -I r124_mask.py MHZ
import fcntl, os, struct, sys, time
import numpy as np
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
P = '/sys/kernel/debug/mt7921_sdr/phy'
F = int(sys.argv[1])
def phy(a, c=0, s=0):
    open(P, 'w').write(f'{a:x} {c:x} {s:x}'); return int(open(P).read().split()[1], 16)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def cap(ch, secs=0.5):
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', ch))
    fcntl.ioctl(fd, START, struct.pack('<II', 40, F)); b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')
def runs(w):
    z = np.concatenate(([0], (w == 0).astype(np.int8), [0])); d = np.diff(z)
    return np.count_nonzero(np.flatnonzero(d == -1) - np.flatnonzero(d == 1) >= 8) / (len(w) / 40e6)
def fl(v):
    i = (((v >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((v & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (i.astype(float) ** 2 + q.astype(float) ** 2)[:len(v) // 40 * 40].reshape(-1, 40).mean(1)
    return 10 * np.log10(np.percentile(p, 10) + 1e-3)
k0 = phy(0x83000124)
try:
    for v in (0x0, 0xf, 0x0, 0x1, 0x2, 0x4, 0x8, 0xe, 0xd, 0xb, 0x7):
        phy(0x83000124, 0x0f000000, v << 24)
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12)); cap(0)
        r4 = runs(cap(0)); cap(1); r5 = runs(cap(1))
        w4 = cap(2)
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 0, 4, 12)); cap(2); w0 = cap(2)
        print(f'{F} +0x124 [27:24] = {v:x}: runs tap 4 {r4:6.0f}/s tap 5 {r5:6.0f}/s; floors LNA 4 -> 0: '
              f'chain 0 {fl(w4[0::2]):5.1f} -> {fl(w0[0::2]):5.1f}, chain 1 {fl(w4[1::2]):5.1f} -> {fl(w0[1::2]):5.1f}',
              flush=True)
finally:
    phy(0x83000124, 0xffffffff, k0); print('restored', hex(phy(0x83000124)))
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); os.close(fd)
