# mt-wifi-sdr evidence (FINDINGS.md "5 GHz, chain 1"); needs SDR mode and /sys/kernel/debug/mt7921_sdr. Run with python3 -I.
import fcntl, os, struct, time, numpy as np
START, STOP, GAIN = 0x40085301, 0x5302, 0x40105304
D = '/sys/kernel/debug/mt7921_sdr/phy'
def phy(a, c, s):
    open(D, 'w').write(f'{a:x} {c:x} {s:x}'); return open(D).read().strip()
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
try:
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 9, 12))
    for tap in list(range(16)) + [4]:
        phy(0x830ad448, 0xf00, tap << 8)
        fcntl.ioctl(fd, START, struct.pack('<II', 40, 2437))
        t0 = time.monotonic(); b = bytearray()
        while time.monotonic() - t0 < 0.4:
            x = os.read(fd, 4 << 20)
            if time.monotonic() - t0 > 0.1: b += x
        fcntl.ioctl(fd, STOP)
        while os.read(fd, 4 << 20): pass
        w = np.frombuffer(bytes(b), '<u4')
        if not len(w): print(f'tap {tap:2d}: no data'); continue
        hi = (w >> 16) & 0xffff; lo = w & 0xffff
        i = ((hi & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((lo & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
        p = (i.astype(float)**2 + q**2)[:len(w)//1024*1024].reshape(-1, 1024).mean(1)
        print(f'tap {tap:2d}: {len(w)/0.3e6:5.1f} Mw/s, distinct words {len(np.unique(w[:200000])):6d}, '
              f'bits 31:30 {np.unique(w >> 30)[:4]}, bits 15:14 {np.unique((w >> 14) & 3)[:4]}, bits 1:0 {np.unique(w & 3)[:4]}, '
              f'floor {10*np.log10(np.percentile(p,10)+1e-9):5.1f} dB, zero words {np.mean(w==0)*100:5.2f} %, '
              f'I/Q corr {np.corrcoef(i[:200000], q[:200000])[0,1]:+.2f}')
finally:
    os.close(fd)
