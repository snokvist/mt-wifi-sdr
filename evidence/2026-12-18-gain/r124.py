# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). Five 1 s captures each: stock, CSD +0x124 [27:24] = 0
# (on CSD chain CSDCH and chain 1), stock again; zero runs, DC and >= 10 MHz noise vs 1-5 MHz.
# usage: python3 -I r124.py MHZ RATE CHAIN CSDCH
import fcntl, os, signal, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../2026-12-18-dual'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L
F, RATE = int(sys.argv[1]), int(sys.argv[2]); L.FREQ = F
C = 0x83000000 + (int(sys.argv[4]) << 16 if len(sys.argv) > 4 else 0)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def cap(secs=1.0):
    fcntl.ioctl(fd, L.START, struct.pack('<II', RATE, F)); b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += r
    fcntl.ioctl(fd, L.STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')
def runs(w):
    z = np.concatenate(([0], (w == 0).astype(np.int8), [0])); d = np.diff(z)
    s, e = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    return np.count_nonzero(e - s >= 8) / (len(w) / RATE / 1e6)
def dc(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    x = (i + 1j * q)[:len(w) // 256 * 256].reshape(-1, 256)
    pw = (np.abs(x) ** 2).mean(1); sel = x[pw <= np.percentile(pw, 20)]
    S = (np.abs(np.fft.fftshift(np.fft.fft(sel * np.hanning(256), axis=1), axes=1)) ** 2).mean(0)
    f = np.fft.fftshift(np.fft.fftfreq(256, 1 / RATE))
    mid = S[(np.abs(f) >= 1) & (np.abs(f) < 5)].mean()
    return 10 * np.log10(S[np.abs(f) < 1].mean() / mid), 10 * np.log10(S[np.abs(f) >= 10].mean() / mid)
fcntl.ioctl(fd, 0x40045306, struct.pack('<I', int(sys.argv[3])))
fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
k = L.phy(C + 0x124); C1 = 0x83010124; k1 = L.phy(C1)
try:
    for name, v in (('stock', k), ('124=0', k & ~0x0f000000), ('stock', k)):
        L.phy(C + 0x124, 0xffffffff, v); L.phy(C1, 0xffffffff, (k1 & ~0x0f000000) if v != k else k1)
        for n in range(5):
            w = cap(); d = dc(w)
            print(f'{F} {RATE} {name:6s} cap {n}: runs {runs(w):6.0f}/s, DC {d[0]:+5.1f} dB, >=10 MHz {d[1]:+5.1f} dB, readback {L.phy(C + 0x124):08x}', flush=True)
finally:
    fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0))
    L.phy(C + 0x124, 0xffffffff, k); L.phy(C1, 0xffffffff, k1); print(hex(L.phy(C1)), 'restored', hex(L.phy(C + 0x124))); os.close(fd)
