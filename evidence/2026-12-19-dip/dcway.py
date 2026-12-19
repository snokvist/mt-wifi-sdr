# mt-wifi-sdr evidence: which way of reopening the gain updates ends with chain 0's AGC on LNA step 4? Receive only, AGC in charge.   sudo python3 -I dcway.py OUT.json
import collections, fcntl, json, mmap, os, random, struct, sys, time
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); G = 0x83000124; F = 0x0f000000
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def at(m):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0
    while n < 100: n += os.readv(fd, [buf]) // 8192
    fcntl.ioctl(fd, 0x5302)
def st(): return [op(0x83000000 + (c << 16) + 0x3ec) >> 28 & 7 for c in (0, 1)]
def words(): return [op(0x830003e0 + o) for o in (0, 12, 16, 24)]
def fixed(t): return lambda: time.sleep(t)
def poll(t):                                            # until chain 0 reads 4, t at most
    def f():
        e = time.monotonic() + t
        while time.monotonic() < e and op(0x830003ec) >> 28 & 7 != 4: pass
    return f
WAYS = {'open 20 ms': fixed(.02), 'open 100 ms': fixed(.1), 'open until 4 reads, 0.1 s': poll(.1), 'open until 4 reads, 0.5 s': poll(.5)}; R = []; print('  at load', st())
C = [(m, w) for m in (2437, 5500, 6130, 6340) for w in WAYS]; random.shuffle(C); T = collections.defaultdict(list)
for m, w in C:
    at(m)
    for _ in range(25):
        a = words(); t = time.monotonic(); op(G, F, F); WAYS[w](); op(G, F, 0); t1 = time.monotonic(); s0 = st(); time.sleep(.1); s = st(); b = words(); late = False
        if random.random() < .2: time.sleep(1); late = words() != b
        T[m, w].append((s, a != b, t1 - t, late, s0 != s))
for k in sorted(T): v = T[k]; n = len(v); print(f'  {k[0]} {k[1]:27s} chain 0 on 4: {sum(x[0][0] == 4 for x in v):2d}  chain 1: {sum(x[0][1] == 4 for x in v):2d}  both: {sum(x[0] == [4, 4] for x in v):2d}  an update seen: {sum(x[1] for x in v):2d}  of {n}   open {1e3 * sum(x[2] for x in v) / n:4.0f} ms   step moved in the next 0.1 s: {sum(x[4] for x in v)}, words after that: {sum(x[3] for x in v)}', flush=True)
json.dump([[*k, v] for k, v in T.items()], open(sys.argv[1], 'w'))
