# mt-wifi-sdr evidence (FINDINGS "TX"): DPLAY with the tone OFF (no RF): random words, so the program's sum of what it
# played proves every word arrived and was played once. usage: dplay_dry.py SECS RATE_MSPS... (env LOOP=1: one ring repeated;
# STREAM=1: a short receive stream before each run (one of these killed the WF bus, s13/); KEEP=1: go on after a run that ran dry, and print the driver's dplay_stat)
import fcntl, os, struct, sys, time
import numpy as np
LOOP, RING = bool(os.environ.get('LOOP')), 24576
secs = float(sys.argv[1])
def stream():                       # a short receive stream first, as mt_tone.py does to tune: it once left the PDA's DMA off
    f = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(f, 0x40045306, struct.pack('<I', 0)); fcntl.ioctl(f, 0x40085301, struct.pack('<II', 40, 5805))
    for _ in range(20): os.read(f, 1 << 20)
    fcntl.ioctl(f, 0x5302); os.close(f)
for r in sys.argv[2:]:
    if os.environ.get('STREAM'): stream()
    rate = float(r) * 1e6; n = int(rate * secs)
    w = np.random.default_rng(n).integers(0, 1 << 32, RING if LOOP else n, dtype=np.uint32) & 0x0fff0fff
    hdr = np.array([0x4c594c50 if LOOP else 0x44594c50, round(128e6 * 256 / rate), int(secs * 1e6) + 100000, 0x0ffe0c00], '<u4')
    fd = os.open('/sys/kernel/debug/mt7921_sdr/play', os.O_WRONLY)
    try: os.write(fd, hdr.tobytes() + w.astype('<u4').tobytes())
    finally: os.close(fd)
    played, us, end, _, late, worst, tot = map(int, open('/sys/kernel/debug/mt7921_sdr/dac').read().split())
    ok = tot == (int(w.sum(dtype=np.uint64)) * (played // len(w)) + int(w[:played % len(w)].sum(dtype=np.uint64))) & 0xffffffff
    print(f'{"loop " if LOOP else ""}{rate / 1e6:5.2f} MS/s: {played} of {n} in {us} us = {played / max(us, 1):.4f} MS/s, end {end}, 16+ cycles late {late} '
          f'({late / max(played, 1) * 100:.3f}%), worst {worst / 32.768:.0f} ns, sum {"OK" if ok else "WRONG"}', flush=True)
    if os.environ.get('KEEP'): print('   ' + open('/sys/kernel/debug/mt7921_sdr/dplay_stat').read().strip().replace('\n', '\n   '), flush=True)
    if not ok or end not in ((1, 4) if os.environ.get('KEEP') else (1,)): sys.exit('stopping')
