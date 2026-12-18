# play constant null words through debugfs play with the tone OFF (no RF): pacing statistics only
import os, sys
import numpy as np
clock, rate, secs = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
sh = int(sys.argv[4]) if len(sys.argv) > 4 else 0          # interpolation: 2^sh outputs per ring word (cycles only)
trace = len(sys.argv) > 5
n = int(rate * secs) >> sh
w = np.full(n, (0xc00 | (0xffe << 16)), '<u4')          # (-1024, -2)
if clock == 'cycles' and sh:
    hdr = [0x00494c50 | (sh | (0x80 if trace else 0)) << 24, round(128e6 * 256 / rate)]
elif clock == 'cycles':
    hdr = [0x43594c50, round(128e6 * 256 / rate)]
else:
    hdr = [0x59414c50, round(256e6 / rate)]
hdr = np.array(hdr + [int(secs * 1e6) + 100000, int(w[0])], '<u4')
fd = os.open('/sys/kernel/debug/mt7921_sdr/play', os.O_WRONLY)
os.write(fd, hdr.tobytes() + w.tobytes()); os.close(fd)
played, us, end, rs, l16, worst, *_ = map(int, open('/sys/kernel/debug/mt7921_sdr/dac').read().split())
print(f'{clock:6s} x{1 << sh} {rate / 1e6:5.3f} MS/s: {played} of {n << sh} in {us} us = {played / max(us, 1):.4f} MS/s, end {end}, '
      f'resyncs {rs}, 16+ cycles late {l16} ({l16 / max(played, 1) * 100:.2f}%), worst {worst / 256 / 128 * 1000:.0f} ns')
if trace:
    import mmap
    fd = os.open('/sys/bus/pci/devices/0000:02:00.0/resource0', os.O_RDONLY | os.O_SYNC)
    m = mmap.mmap(fd, 0x100000, mmap.MAP_SHARED, mmap.PROT_READ)
    t = np.frombuffer(bytes(m[0x83c00:0x87c00]), '<u4').astype(np.int64) / 256     # cycles late
    lp = 1 << sh
    print('lateness (cycles) of outputs 0..47:', ' '.join(f'{x:.0f}' for x in t[:48]))
    for ph in range(lp):
        v = t[64:][ph::lp]
        print(f'  output index mod {lp} = {ph}: mean {v.mean():.1f} max {v.max():.0f} late16 {np.mean(v >= 16) * 100:.0f}%')
