"""Is a change of the digital gain always taken over? +12 and +24 in turn, the noise floor as sdr_check.py takes it, on a quiet and on a
busy channel. Off by more than 2 dB from 12.0 on the quiet one: the driver's fault; only on the busy one: traffic."""
import fcntl, os, struct, numpy as np
START, STOP, GAIN, TUNE, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40085305, 0x40045306
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def floor(g):
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 9, g)); b = b''
    while len(b) < 48 << 20: b += os.read(fd, 4 << 20)
    w = np.frombuffer(b, '<u4')[8 << 20:]; w = w[:len(w) // 1024 * 1024]; i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.float32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.float32) - 0x2000
    p = np.sort((i * i + q * q).reshape(-1, 1024).mean(1)); return 10 * np.log10(p[:len(p) // 10].mean()), np.mean(p > 8 * p[len(p) // 20]) * 100
try:
    for mhz in (5500, 2450):
        for c in (0, 1):
            fcntl.ioctl(fd, CHAIN, struct.pack('<I', c)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', mhz * 10**6)); fcntl.ioctl(fd, START, struct.pack('<II', 40, mhz))
            r = [(floor(24), floor(12)) for _ in range(20)]; d = np.array([a[0] - b[0] for a, b in r]); fcntl.ioctl(fd, STOP)
            while os.read(fd, 4 << 20): pass
            print(f'{mhz} chain {c}: step median {np.median(d):.1f} dB, {d.min():.1f} to {d.max():.1f}, off by > 2 dB {int((abs(d - 12) > 2).sum())} of {len(d)}, channel busy {np.median([x[1] for a in r for x in a]):.0f} %; floors at +24:', ' '.join(f'{a[0]:.0f}' for a, _ in r), flush=True)
finally: os.close(fd)
