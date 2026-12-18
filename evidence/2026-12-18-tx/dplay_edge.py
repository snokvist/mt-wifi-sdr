# mt-wifi-sdr evidence (FINDINGS "TX"): DPLAY edge cases, tone OFF: odd sample counts, the time limit, an underrun.
import os, sys
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; bad = 0
def play(n, rate, maxus):
    w = np.random.default_rng(n).integers(0, 1 << 32, n, dtype=np.uint32) & 0x0fff0fff
    fd = os.open(D + 'play', os.O_WRONLY)
    try: os.write(fd, np.array([0x44594c50, round(128e6 * 256 / rate), maxus, 0x0ffe0c00], '<u4').tobytes() + w.astype('<u4').tobytes())
    finally: os.close(fd)
    played, us, end, _, late, worst, tot = map(int, open(D + 'dac').read().split())
    return played, us, end, worst, tot == int(w[:played].sum(dtype=np.uint64)) & 0xffffffff
def check(name, ok, r):
    global bad; bad += not ok
    print(f'{"ok  " if ok else "FAIL"} {name}: played {r[0]}, {r[1]} us, end {r[2]}, worst {r[3] / 32.768:.0f} ns, sum {"OK" if r[4] else "WRONG"}', flush=True)
for n in (1, 7, 8, 15, 16, 17, 4095, 4096, 4097, 4103, 4104, 4111, 4112, 4113, 8192, 8200, 24575, 24576, 24577, 24592, 49153, 100003):
    r = play(n, 4e6, 200000); check(f'{n} samples', r[0] == n and r[2] == 1 and r[4], r)
    if not (r[4] and r[2] in (1, 4)): sys.exit('stopping')
r = play(200000, 1e6, 20000); check('time limit 20 ms', r[2] == 3 and 20000 <= r[0] <= 25000 and r[4], r)
old = open(D + 'dplay_chunk').read(); open(D + 'dplay_chunk', 'w').write('16')
r = play(2000000, 4e6, 600000); check('underrun (64-byte messages)', r[2] == 4 and r[4], r)
open(D + 'dplay_chunk', 'w').write(old)
r = play(100000, 4e6, 200000); check('normal run after it', r[0] == 100000 and r[2] == 1 and r[4], r)
sys.exit(bad > 0)
