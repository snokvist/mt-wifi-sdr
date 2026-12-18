# play constant null words through debugfs play with the tone OFF (no RF): pacing statistics only
import os, sys
import numpy as np
clock, rate, secs = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
n = int(rate * secs)
w = np.full(n, (0xc00 | (0xffe << 16)), '<u4')          # (-1024, -2)
if clock == 'cycles':
    hdr = [0x43594c50, round(128e6 * 256 / rate)]
else:
    hdr = [0x59414c50, round(256e6 / rate)]
hdr = np.array(hdr + [int(secs * 1e6) + 100000, int(w[0])], '<u4')
fd = os.open('/sys/kernel/debug/mt7921_sdr/play', os.O_WRONLY)
os.write(fd, hdr.tobytes() + w.tobytes()); os.close(fd)
played, us, end, rs, l16, worst = map(int, open('/sys/kernel/debug/mt7921_sdr/dac').read().split())
print(f'{clock:6s} {rate / 1e6:5.3f} MS/s: {played} of {n} in {us} us = {played / max(us, 1):.4f} MS/s, end {end}, '
      f'resyncs {rs}, 16+ cycles late {l16} ({l16 / max(played, 1) * 100:.2f}%), worst {worst / 256 / 128 * 1000:.0f} ns')
