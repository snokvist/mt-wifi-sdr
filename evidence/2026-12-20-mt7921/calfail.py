"""Failed VCO calibrations on the real card (test build that tunes past the range): are they reported, and is the next tune right?
usage: calfail.py SCANDIR"""
import errno, fcntl, os, random, struct, sys, time
START, STOP, INFO, TUNE, GAIN, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40085305, 0x40105304, 0x40045306
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); scan = sys.argv[1]; bad = 0
def rf(a):
    with open('/sys/kernel/debug/mt7921_sdr/rf', 'w') as h: h.write(f'0 {a:x}')
    return int(open('/sys/kernel/debug/mt7921_sdr/rf').read().split()[1], 16)
def tune(m):
    try: fcntl.ioctl(fd, TUNE, struct.pack('<Q', m * 10**6)); return 0
    except OSError as e: return e.errno
def start(m):
    try: fcntl.ioctl(fd, START, struct.pack('<II', 40, m)); return 0
    except OSError as e: return e.errno
def stop():
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
def info(): i = struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, INFO, bytes(56))); return dict(drops=i[2], seq=i[3], dev=i[4], on=i[6], mhz=i[8])
def check(name, ok, more=''):
    global bad
    bad += not ok; print('ok  ' if ok else 'FAIL', name, more, flush=True)
V = {}
for n in os.listdir(scan):
    if n.endswith('.a'): V[int(n[:-2])] = {int(r, 16): int(x, 16) for b, r, x in (l.split() for l in open(f'{scan}/{n}') if l.strip()) if b == '1'}
def right(f):
    v = V[f]; return abs((rf(0xd74) >> 16) - (v[0xd74] >> 16)) < 200 and rf(0xd78) & 7 == v[0xd78] & 7 and abs((rf(0xdac) & 0x3fffffff) - (v[0xdac] & 0x3fffffff)) <= 2 and not rf(0x240) >> 28 and not (rf(0xcc4) ^ v[0xcc4]) >> 29
def flow(s):
    n = 0; t = time.monotonic()
    while time.monotonic() - t < s: n += len(os.read(fd, 4 << 20))
    return n / (time.monotonic() - t) / 1e6
try:
    fails = {}
    for name, good, ms in (('2.4 GHz', 2437, [2480, 2500, 2540, 2580, 2620, 2660, 2700, 2800, 3000, 3200, 2400, 2300, 2200, 2100, 2000, 1900, 1800]),
                           ('5 GHz', 5500, [5850, 5950, 6050, 6150, 6250, 6400, 6600, 6900, 7200, 5150, 5000, 4800, 4600, 4400, 4200, 4000, 3800])):
        fails[good] = []
        for m in ms:
            e = tune(m); d = rf(0xd74); rail = d >> 16 in (0, 0xffff); print(f'  {name} {m}: {errno.errorcode.get(e, "ok")}, result {d:08x}, latch {rf(0xd78) & 7}, word {rf(0xca8):08x}')
            check(f'{m} MHz: error exactly when out of range', (e == errno.EIO) == rail)
            if e: fails[good].append(m); e2 = tune(good); check(f'{good} MHz right after it', e2 == 0 and right(good), f'{e2}')
    print('failed calibrations at', fails, flush=True)
    for good, bads in fails.items():
        if not bads: check(f'a failure seen near {good} MHz', False); continue
        x = bads[0]
        check(f'START at {x} MHz refused', start(x) == errno.EIO); check(f'START at {good} after it', start(good) == 0 and right(good))
        r = flow(.5); check('samples come', abs(r - 160) < 5 and not (info()['drops'] or info()['dev'] or info()['seq']), f'{r:.0f} MB/s {info()}')
        check(f'TUNE to {x} while streaming: EIO', tune(x) == errno.EIO, str(info()))
        check(f'TUNE back to {good} while streaming', tune(good) == 0 and right(good)); r = flow(.5); i = info()
        check('the stream goes on', abs(r - 160) < 5 and i['on'] == 1 and not (i['drops'] or i['dev'] or i['seq']), f'{r:.0f} MB/s {i}')
        other = 5500 if good == 2437 else 2437
        if fails[other]:
            y = fails[other][0]; e = tune(y); check(f'TUNE to {y} in the other band while streaming: EIO', e == errno.EIO, str(info()))
            e = start(good) if not info()['on'] else tune(good); check(f'back at {good}', e == 0 and right(good), f'{e} {info()}')
        stop()
    random.seed(2); wrong = 0; good = sorted(V)
    for _ in range(60):
        b = random.choice([x for v in fails.values() for x in v]); g = random.choice(good); wrong += tune(b) != errno.EIO; wrong += tune(g) != 0 or not right(g)
    check('60 failures, each followed by a tune to a random channel', wrong == 0, f'wrong {wrong}')
finally: os.close(fd)
print('PASS' if not bad else f'FAIL: {bad}'); sys.exit(bad > 0)
