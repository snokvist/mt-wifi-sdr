# TRANSMITTER OFF, readback test build: how late does a store get through, by the feeder's settings?  timing2.py TOOLS SECONDS OUT "MS/s batch=60 pace=200 ..." ...
import fcntl, os, struct, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
D = '/sys/kernel/debug/mt7921_sdr/'; LOG = 0x00403c00; BASE = dict(batch=60, spin='N', split='N', prefetch=4, burst=3, pace=200, chunk=8)
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
put = lambda n, v: open(D + n, 'w').write(str(v)); put('tx_dry', 'Y'); os.sched_setaffinity(0, T.quiet_cpus()); f = os.open(D + 'phy', os.O_RDWR)
def phy(a): os.pwrite(f, f'{a:x} 0 0'.encode(), 0); return int(os.pread(f, 100, 0).split()[1], 16)
x = np.random.default_rng(1).integers(-9000, 9000, 1 << 17, dtype=np.int16).tobytes(); R = {}; bad = {}; t0 = time.time(); n = 0
while time.time() < t0 + float(sys.argv[2]):
    c = sys.argv[4 + n % len(sys.argv[4:])]; n += 1; a = c.split(); rate = float(a[0]) * 1e6
    if bad.get(c, 0) > 3: continue
    for k, v in {**BASE, **dict(q.split('=') for q in a[1:])}.items(): put('dplay_' + k, v)
    fd = os.open('/dev/mt7921_sdr', os.O_RDWR); res = bytearray(24); err = 0
    try:
        fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate))); t = time.time()
        try:
            while time.time() < t + 3: os.write(fd, x)
        except BrokenPipeError: pass
        try: fcntl.ioctl(fd, T.TX_STOP, res, True)
        except OSError as e: err = e.errno
    finally: os.close(fd)
    end = struct.unpack(T.RES, res)[1]
    if end != 3 or err: bad[c] = bad.get(c, 0) + 1; continue
    w = np.array([phy(LOG + 4 * k) for k in range(4096)], dtype=np.uint32); p = round(32768e6 / rate) / 256; e = (w - w[0]).astype(np.int32) - np.arange(4096) * p; R.setdefault(c, []).append(e - np.percentile(e[64:], 5))
for k, v in BASE.items(): put('dplay_' + k, v)
put('dplay_pace', 150); put('tx_dry', 'N'); np.savez(sys.argv[3], **{k.replace(' ', '_').replace('/', '_'): np.stack(v) for k, v in R.items()})
for c in sys.argv[4:]:
    if c not in R: print(f'{c:34s} never completed ({bad.get(c)})'); continue
    e = np.stack(R[c])[:, 64:]; h = np.maximum(e - 1.3, 0)
    print(f'{c:34s} {len(R[c]):3d} blocks, {bad.get(c, 0)} bad; % of samples late by', ' '.join(f'{q}:{100 * np.mean(e > q):.3f}' for q in (2, 4, 7, 10, 14, 20)), f'worst {e.max():.0f}, square {np.mean(h ** 2):.3f}, by those over 7: {np.sum(h[e > 7] ** 2) / h.size:.3f}', flush=True)
