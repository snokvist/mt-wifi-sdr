# mt-wifi-sdr evidence (FINDINGS "6 GHz"). No 6 GHz access point is in range, so the tuning check uses the
# desk's 1080p60 pixel-clock harmonics (k x 148.507 MHz; k = 35 at 5197.75 on 5 GHz as the control, k = 40..43
# at 5940.3 / 6088.8 / 6237.3 / 6385.8 MHz). Both chains (chain 2), 40 MS/s, manual gain 4,4,12, 1 s per
# centre; two centres 10 MHz apart per line: a line at the same absolute frequency in both is real RF and
# the synthesizer is right. Prints the floor, busy share, frames and the strongest narrow lines per centre.
# usage: python3 -I sixg_check.py
import fcntl, os, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../tools'))
from bench_compare import report                                          # noqa: E402
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
K = 148.507
CENTRES = [5190, 5200, 5935, 5945, 6085, 6095, 6235, 6245, 6380, 6390, 6175]
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2))
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))


def cap(f, secs=1.0):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, f))
    b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.3 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.3:
            b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20):
        pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')


def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192


N = 1 << 16                                     # 610 Hz bins at 40 MS/s
try:
    for f in CENTRES:
        w = cap(f)
        for j in (0, 1):
            x = iq(w[j::2])
            report(f'{f} chain {j}', x, int((w[j::2] == 0).sum()), 40e6)
            k = len(x) // N
            S = (np.abs(np.fft.fftshift(np.fft.fft(x[:k * N].reshape(k, N) * np.hanning(N), axis=1), axes=1)) ** 2).mean(0)
            fr = f + np.fft.fftshift(np.fft.fftfreq(N, 1 / 40e6)) / 1e6
            db = 10 * np.log10(S / np.median(S))
            ok = (np.abs(fr - f) > 0.05) & (np.abs(fr - f) < 16)      # skip DC and the filter edges
            idx = np.flatnonzero(ok & (db > 10))
            peaks = []
            for i in idx[np.argsort(-db[idx])]:
                if all(abs(i - p) > 20 for p in peaks):
                    peaks.append(i)
                if len(peaks) == 5:
                    break
            near = ', '.join(f'{fr[i]:.3f} MHz +{db[i]:.1f} dB' + (f' (k={round(fr[i] / K)} '
                             f'{fr[i] - round(fr[i] / K) * K:+.3f})' if abs(fr[i] - round(fr[i] / K) * K) < 0.2 else '')
                             for i in sorted(peaks))
            print(f'    lines: {near or "none > 10 dB"}', flush=True)
finally:
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
    os.close(fd)
