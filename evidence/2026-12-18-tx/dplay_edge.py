# mt-wifi-sdr evidence (FINDINGS "TX"): DPLAY edge cases, tone OFF: odd sample counts, the time limit, the feed stopping
# half way (unreadable source memory: the program must run dry, not repeat the ring), and a signal during both modes.
import ctypes, mmap, os, signal, sys, time
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; bad = 0
def play(n, rate, maxus):
    w = np.random.default_rng(n).integers(0, 1 << 32, n, dtype=np.uint32) & 0x0fff0fff
    fd = os.open(D + 'play', os.O_WRONLY)
    try: os.write(fd, np.array([0x44594c50, round(128e6 * 256 / rate), maxus, 0x0ffe0c00], '<u4').tobytes() + w.astype('<u4').tobytes())
    finally: os.close(fd)
    played, us, end, late, worst, tot = map(int, open(D + 'play').read().split())
    return played, us, end, worst, tot == int(w[:played].sum(dtype=np.uint64)) & 0xffffffff
def check(name, ok, r):
    global bad; bad += not ok
    print(f'{"ok  " if ok else "FAIL"} {name}: played {r[0]}, {r[1]} us, end {r[2]}, worst {r[3] / 32.768:.0f} ns, sum {"OK" if r[4] else "WRONG"}', flush=True)
for n in (1, 7, 8, 15, 16, 17, 4095, 4096, 4097, 4103, 4104, 4111, 4112, 4113, 8192, 8200, 24575, 24576, 24577, 24592, 49153, 100003):
    r = play(n, 4e6, 200000); check(f'{n} samples', r[0] == n and r[2] == 1 and r[4], r)
    if not (r[4] and r[2] in (1, 4)): sys.exit('stopping')
r = play(200000, 1e6, 20000); check('time limit 20 ms', r[2] == 3 and 20000 <= r[0] <= 25000 and r[4], r)
def raw(fd, addr, n): c = ctypes.CDLL(None, use_errno=True); c.write.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]; return c.write(fd, addr, n)
def res(w): p, us, end, _, worst, tot = map(int, open(D + 'play').read().split()); k = len(w); return p, us, end, worst, tot == (int(w.sum(dtype=np.uint64)) * (p // k) + int(w[:p % k].sum(dtype=np.uint64))) & 0xffffffff
n = 1 << 20; m = mmap.mmap(-1, 2 * 4 * n); a = np.frombuffer(m, '<u4'); w = np.random.default_rng(5).integers(0, 1 << 32, n, dtype=np.uint32) & 0x0fff0fff
a[:4] = [0x44594c50, round(128e6 * 256 / 4e6), 900000, 0x0ffe0c00]; a[4:n] = w[:n - 4]; base = a.ctypes.data
ctypes.CDLL(None).mprotect(ctypes.c_void_p(base + 4 * n), ctypes.c_size_t(4 * n), 0)      # the second half can't be read
fd = os.open(D + 'play', os.O_WRONLY); x = raw(fd, base, 8 * n); os.close(fd); r = res(w); check('feed stops half way', x == -1 and r[2] == 2 and n - 16384 < r[0] <= n and r[4], r)
signal.signal(signal.SIGALRM, lambda *_: None)
for name, magic, k in (('signal, streaming', 0x44594c50, 4000000), ('signal, repeated ring', 0x4c594c50, 24576)):
    w = np.random.default_rng(k).integers(0, 1 << 32, k, dtype=np.uint32) & 0x0fff0fff; b = np.array([magic, round(128e6 * 256 / 4e6), 1100000, 0x0ffe0c00], '<u4').tobytes() + w.astype('<u4').tobytes()
    fd = os.open(D + 'play', os.O_WRONLY); signal.setitimer(signal.ITIMER_REAL, 0.3); os.write(fd, b); os.close(fd); r = res(w)
    # the stopped ring's first 2048 words were replaced, so its sum can't match
    check(name, r[2] == 2 and 200000 < r[1] < 400000 and (r[4] or k == 24576), r)
for name, h in (('too fast', [0x44594c50, 5599, 100000, 0]), ('too slow', [0x44594c50, 655361, 100000, 0]), ('over 8 s', [0x44594c50, 6554, 8000001, 0]), ('old header', [0x43594c50, 6554, 100000, 0])):
    try: fd = os.open(D + 'play', os.O_WRONLY); os.write(fd, np.array(h + [0] * 64, '<u4').tobytes()); ok = False
    except OSError as e: ok = e.errno == 22
    finally: os.close(fd)
    bad += not ok; print(f'{"ok  " if ok else "FAIL"} refused: {name}', flush=True)
r = play(100000, 4e6, 200000); check('normal run after it', r[0] == 100000 and r[2] == 1 and r[4], r)
sys.exit(bad > 0)
