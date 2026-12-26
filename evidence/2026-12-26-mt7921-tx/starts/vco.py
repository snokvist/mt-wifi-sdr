# Which VCO band does the MT7921 take at each tune?  Transmitter off.   python3 vco.py OUT N
import fcntl, json, os, struct, sys, time
from collections import Counter
TUNE = 0x40085305; RF = '/sys/kernel/debug/mt7921_sdr/rf'; N = int(sys.argv[2])
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('started with the transmitter allowed')
def rf(p, r):
    with open(RF, 'w') as f: f.write(f'{p:x} {r:x}')
    return int(open(RF).read().split()[1], 16)
def tune(hz):
    fd = os.open('/dev/mt7921_sdr', os.O_RDWR); t = time.monotonic()
    try: fcntl.ioctl(fd, TUNE, struct.pack('<Q', hz))
    finally: os.close(fd)
    return time.monotonic() - t
res = []
for k in range(N):
    for khz in (0, 48, 56):
        dt = tune(5745000000 + khz * 1000); r = {f'{a:03x}': rf(0, a) for a in (0xc0c, 0xd74, 0xd78, 0xd7c, 0xc04, 0xc08, 0xcc4, 0xcc8)}; res.append(dict(khz=khz, t=time.time(), ms=1e3 * dt, **r))
json.dump(res, open(sys.argv[1], 'w'))
code = lambda r: r['c0c'] >> 22 & 7
print('band code, all:', Counter(map(code, res)))
for khz in (0, 48, 56): q = [r for r in res if r['khz'] == khz]; print(khz, 'kHz: codes', dict(Counter(map(code, q))), 'result d74[31:16]', {c: (min(r['d74'] >> 16 for r in q if code(r) == c), max(r['d74'] >> 16 for r in q if code(r) == c)) for c in set(map(code, q))}, 'tune ms %.0f to %.0f' % (min(r['ms'] for r in q), max(r['ms'] for r in q)))
print('in turn:', ''.join(str(code(r)) for r in res[:150]))
for a in ('d78', 'd7c', 'cc4', 'cc8', 'c04', 'c08'): print(a, {f'{v:08x}': n for v, n in Counter(r[a] for r in res).most_common(6)})
