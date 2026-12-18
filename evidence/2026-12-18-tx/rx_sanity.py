# mt-wifi-sdr evidence (FINDINGS "TX"). Does the MT7922 still receive? 0.5 s at 40 MS/s, chain 0, 5805 MHz: RMS of I/Q
# (14-bit words, I [29:16], Q [13:0]) and the share of words that are exactly zero.
import fcntl, os, struct, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0)); fcntl.ioctl(fd, 0x40085301, struct.pack('<II', 40, 5805))
buf = bytearray(); t0 = time.time()
while time.time() - t0 < 0.5:
    buf += os.read(fd, 4 << 20)
fcntl.ioctl(fd, 0x5302)
while os.read(fd, 4 << 20): pass
os.close(fd)
w = np.frombuffer(bytes(buf[:len(buf) // 4 * 4]), '<u4')[20000:]
sx = lambda v: np.where(v >= 8192, v.astype(np.int32) - 16384, v.astype(np.int32))
i, q = sx((w >> 16) & 0x3fff), sx(w & 0x3fff)
print(f'rx: {len(w)} words, rms I {np.sqrt(np.mean(i.astype(float) ** 2)):.1f} Q {np.sqrt(np.mean(q.astype(float) ** 2)):.1f}, '
      f'zero words {np.mean(w == 0) * 100:.2f}%')
