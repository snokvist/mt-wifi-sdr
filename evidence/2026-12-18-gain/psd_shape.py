# mt-wifi-sdr evidence (FINDINGS "What blanks taps 4/5"). Noise-only PSD shape (quietest 20 % of 6.4 us blocks)
# relative to the 1-5 MHz level, chain 0 (tap 4) and chain 2 (both), with chain 0 CSD +0x11c stock / bit 24 / bit 19.
# usage: python3 -I psd_shape.py MHZ
import fcntl, os, signal, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../2026-12-18-dual'))
import lane_scan as L
F = int(sys.argv[1]); L.FREQ = F
CSD0 = 0x83000000
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def cap(secs=2.0):
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, F)); b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += r
    fcntl.ioctl(fd, L.STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')
def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q)
def quiet_psd(x, nfft=256):
    k = len(x) // nfft
    X = x[:k * nfft].reshape(k, nfft)
    pw = (np.abs(X) ** 2).mean(1)
    sel = X[pw <= np.percentile(pw, 20)]          # quietest 20 % of blocks: noise only
    S = (np.abs(np.fft.fftshift(np.fft.fft(sel * np.hanning(nfft), axis=1), axes=1)) ** 2).mean(0)
    return 10 * np.log10(S)
k0 = L.phy(CSD0 + 0x11c)
out = {}
for chain in (0, 2):
    fcntl.ioctl(fd, 0x40045306, struct.pack('<I', chain))
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    for name, v in (('stock', k0), ('b24', k0 | 1 << 24), ('b19', k0 | 1 << 19)):
        L.phy(CSD0 + 0x11c, 0xffffffff, v)
        w = cap(); L.phy(CSD0 + 0x11c, 0xffffffff, k0)
        ws = [w] if chain == 0 else [w[0::2], w[1::2]]
        for j, x in enumerate(ws):
            out[(chain, j, name)] = quiet_psd(iq(x))
fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0))
os.close(fd)
f = np.fft.fftshift(np.fft.fftfreq(256, 1 / 40))
bands = [(-20, -15), (-15, -10), (-10, -5), (-5, -1), (-1, 1), (1, 5), (5, 10), (10, 15), (15, 20)]
print('quietest-20%-block PSD, dB vs own 1-5 MHz level, per MHz band:', '  '.join(f'{a:+d}..{b:+d}' for a, b in bands))
ref = lambda S: S[((f >= 1) & (f < 5)) | ((f > -5) & (f <= -1))].mean()
for (chain, j, name), S in out.items():
    d = S - ref(S)
    print(f'{F} chain-mode {chain} word {j} {name}: ' + '  '.join(f'{d[(f >= a) & (f < b)].mean():+5.1f}' for a, b in bands))
print('restored 0x8300011c', hex(L.phy(CSD0 + 0x11c)))
