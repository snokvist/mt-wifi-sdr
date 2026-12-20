"""Every scanned channel tuned in order, then twice shuffled (with band changes), then while streaming: does each tune succeed, how long does it take,
is the calibration the vendor's (latch 0xd78 [2:0], result 0xd74 [31:16], word 0xdac within 2 steps: the vendor rounds it coarser), and are 0x240 and 0xcc4 back as the vendor leaves them?
usage: tunecal.py SCANDIR"""
import fcntl, os, random, struct, sys, time
START, STOP, INFO, TUNE = 0x40085301, 0x5302, 0x80385303, 0x40085305
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); scan = sys.argv[1]
def rf(a):
    with open('/sys/kernel/debug/mt7921_sdr/rf', 'w') as h: h.write(f'0 {a:x}')
    return int(open('/sys/kernel/debug/mt7921_sdr/rf').read().split()[1], 16)
fs = sorted(int(n[:-2]) for n in os.listdir(scan) if n.endswith('.a')); V = {}
for f in fs: V[f] = {int(r, 16): int(x, 16) for b, r, x in (l.split() for l in open(f'{scan}/{f}.a') if l.strip()) if b == '1'}
random.seed(1); bad = 0
def go(name, order, after=lambda: None):
    global bad
    ms, df, wrong, fail = [], [], [], []
    for f in order:
        t = time.monotonic()
        try: fcntl.ioctl(fd, TUNE, struct.pack('<Q', f * 10**6))
        except OSError as e: fail.append((f, e.strerror)); continue
        ms.append((time.monotonic() - t) * 1e3); v = V[f]; df.append(abs((rf(0xd74) >> 16) - (v[0xd74] >> 16)))
        if rf(0xd78) & 7 != v[0xd78] & 7 or abs((rf(0xdac) & 0x3fffffff) - (v[0xdac] & 0x3fffffff)) > 2 or rf(0x240) >> 28 or (rf(0xcc4) ^ v[0xcc4]) >> 29: wrong.append(f)
        after()
    bad += len(wrong) + len(fail); ms.sort()
    print(f'{name}: {len(order)} tunes, failed {fail}, not as the vendor {wrong}, result off by at most {max(df, default=-1)}, ms median {ms[len(ms)//2]:.1f} worst {ms[-1]:.1f}' if ms else f'{name}: all failed {fail}', flush=True)
try:
    go('in order', fs); s = fs * 2; random.shuffle(s); go('shuffled', s)
    for band in ([f for f in fs if f < 3000], [f for f in fs if f > 3000]):
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', band[0] * 10**6)); fcntl.ioctl(fd, START, struct.pack('<II', 40, band[0])); s = band * 2; random.shuffle(s)
        go(f'streaming, {band[0]}..{band[-1]}', s, lambda: [os.read(fd, 4 << 20) for _ in range(4)])
        i = struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, INFO, bytes(56))); print(f'   stream: drops {i[2]}, seq {i[3]}, device gaps {i[4]}, still on {i[6]}'); fcntl.ioctl(fd, STOP)
        while os.read(fd, 4 << 20): pass
    for hz in (2390000000, 2500000000, 5150000000, 5850000000): fcntl.ioctl(fd, TUNE, struct.pack('<Q', hz)); print('edge', hz, 'ok', f'result {rf(0xd74):08x}')
finally: os.close(fd)
print('PASS' if not bad else f'FAIL: {bad}'); sys.exit(bad > 0)
