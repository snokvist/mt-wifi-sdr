import fcntl, os, struct, time, numpy as np
START, STOP, INFO, GAIN, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40045306
P = '/sys/kernel/debug/mt7921_sdr/phy'
def phy(a, c, s): open(P, 'w').write(f'{a:x} {c:x} {s:x}'); return open(P).read().strip()
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def floor(chain):
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', chain))
    fcntl.ioctl(fd, START, struct.pack('<II', 40, 5500))
    t0 = time.monotonic(); b = bytearray()
    while time.monotonic() - t0 < 0.5: b += os.read(fd, 4 << 20)
    info = struct.unpack_from('<QQQIIIIIII', fcntl.ioctl(fd, INFO, bytes(56)))
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    w = np.frombuffer(bytes(b[len(b)//2//4*4:]), '<u4')
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (np.abs(i + 1j*q)[:len(w)//40*40].reshape(-1, 40)**2).mean(1)
    return 10*np.log10(np.percentile(p, 10)), info[-1]
fcntl.ioctl(fd, START, struct.pack('<II', 40, 5500)); fcntl.ioctl(fd, STOP)
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
for label in ('both +12', 'chain 1 digital 0'):
    if label != 'both +12': print(phy(0x83010108, 0x3f000000, 0))
    for c in (0, 1):
        f, ic = floor(c); print(f'{label}: CHAIN {c} -> INFO.chain {ic}, floor {f:.1f} dB')
try:
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2))
except OSError as e: print('CHAIN 2:', e)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); os.close(fd)
