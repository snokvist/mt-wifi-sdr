# mt-wifi-sdr evidence (FINDINGS.md "5 GHz, chain 1"); needs SDR mode and /sys/kernel/debug/mt7921_sdr. Run with python3 -I.
import fcntl, os, struct, time, numpy as np
START, STOP, GAIN = 0x40085301, 0x5302, 0x40105304
D = '/sys/kernel/debug/mt7921_sdr/phy'
def phy(a, c, s):
    open(D, 'w').write(f'{a:x} {c:x} {s:x}'); return open(D).read().strip()
def cap(fd, secs=0.5):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, 2437))
    t0 = time.monotonic(); b = bytearray()
    while time.monotonic() - t0 < secs + 0.2:
        x = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += x
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    w = np.frombuffer(bytes(b), '<u4'); i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (i.astype(float)**2 + q**2)[:len(w)//1024*1024].reshape(-1, 1024).mean(1)
    return 10*np.log10(np.percentile(p, 10))
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
try:
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 9, 12))
    for dig1 in (12, 0, 12):
        print(phy(0x83010108, 0x3f000000, (dig1 & 0x3f) << 24), end='  ')
        for tap in (4, 5):
            phy(0x830ad448, 0xf00, tap << 8)
            print(f'tap {tap} floor {cap(fd):5.1f} dB', end='  ')
        print(f'(chain 1 digital {dig1:+d})')
    phy(0x830ad448, 0xf00, 0x400)
finally:
    os.close(fd)
