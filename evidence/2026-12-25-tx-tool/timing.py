# TRANSMITTER OFF, test build with DP_TIMING: how late are samples, by the feeder's settings?  tim.py TOOLS light|readback N OUT RATE:GROUP:SPIN[:PACE[:CHUNK]] ...
import fcntl, os, struct, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
D = '/sys/kernel/debug/mt7921_sdr/'; LOG = 0x00403c00; mode = sys.argv[2]; N = int(sys.argv[3])
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
put = lambda n, v: open(D + n, 'w').write(str(v)); put('tx_dry', 'Y'); os.sched_setaffinity(0, T.quiet_cpus())
f = os.open(D + 'phy', os.O_RDWR)
def phy(a): os.pwrite(f, f'{a:x} 0 0'.encode(), 0); return int(os.pread(f, 100, 0).split()[1], 16)
x = np.random.default_rng(1).integers(-9000, 9000, 1 << 17, dtype=np.int16).tobytes(); R = {}
for rep in range(N):
    for c in sys.argv[5:]:
        a = c.split(':'); rate = float(a[0]) * 1e6; put('dplay_batch', a[1]); put('dplay_spin', 'NY'[int(a[2])]); put('dplay_pace', a[3] if len(a) > 3 else 150); put('dplay_chunk', a[4] if len(a) > 4 else 8)
        fd = os.open('/dev/mt7921_sdr', os.O_RDWR); res = bytearray(24)
        try:
            fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate))); t = time.time()
            try:
                while time.time() < t + 4: os.write(fd, x)
            except BrokenPipeError: pass
            try: fcntl.ioctl(fd, T.TX_STOP, res, True)
            except OSError: pass
        finally: os.close(fd)
        end = struct.unpack(T.RES, res)[1]
        if end != 3: print(c, 'ended', end); continue
        w = np.array([phy(LOG + 4 * k) for k in range(4096)], dtype=np.uint32); p = round(32768e6 / rate) / 256
        if mode == 'light': e = -w.astype(np.int32) / 256
        else: e = (w - w[0]).astype(np.int32) - np.arange(4096) * p; e -= np.percentile(e[64:], 5)
        R.setdefault(c, []).append(e)
put('dplay_batch', 60); put('dplay_spin', 'N'); put('dplay_pace', 150); put('dplay_chunk', 8); put('tx_dry', 'N'); np.savez(sys.argv[4], **R)
for c, v in R.items():
    e = np.stack(v)[:, 64:]
    if mode == 'light': late = np.maximum(e, 0); print(f'{c:18s} {len(v)} blocks: usual slack {-np.median(e):.1f}; issued late: {100 * np.mean(e > .5):.2f} % of samples, > 3 cycles {100 * np.mean(e > 3):.3f} %, > 8 {100 * np.mean(e > 8):.3f} %, worst {e.max():.0f}; error power (late^2) {np.mean(late ** 2):.3f}')
    else: print(f'{c:18s} {len(v)} blocks: through late: > 2 cycles {100 * np.mean(e > 2):.2f} %, > 6 {100 * np.mean(e > 6):.3f} %, > 12 {100 * np.mean(e > 12):.3f} %, > 25 {100 * np.mean(e > 25):.3f} %, worst {e.max():.0f}; mean square {np.mean(np.maximum(e, 0) ** 2):.2f}')
