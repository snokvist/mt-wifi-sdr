# TRANSMITTER OFF (this build cannot switch it on): when do samples leave?   tim.py TOOLS through|slack N RATE[:name=value,...] ...
#  through: the store read back, low rates only: how much later than usual it was through.  slack: at any rate, how long before its deadline the program was ready (negative: late)
import fcntl, os, struct, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
D = '/sys/kernel/debug/mt7921_sdr/'; LOG = 0x00403c00; mode, N = sys.argv[2], int(sys.argv[3]); put = lambda n, v: open(D + n, 'w').write(str(v)); put('tx_dry', 'Y'); STD = dict(dplay_batch=60, dplay_pace=150, dplay_chunk=8, dplay_arm=2048, dplay_msgns=800, dplay_quiet=3)
f = os.open(D + 'phy', os.O_RDWR); x = np.random.default_rng(1).integers(-9000, 9000, 1 << 17, dtype=np.int16).tobytes()
def phy(a): os.pwrite(f, f'{a:x} 0 0'.encode(), 0); return int(os.pread(f, 100, 0).split()[1], 16)
for c in sys.argv[4:]:
    a, _, o = c.partition(':'); rate = float(a) * 1e6; k = dict(STD, **{'dplay_' + v.split('=')[0]: v.split('=')[1] for v in o.split(',') if v}); [put(n, v) for n, v in k.items()]; E = []; ends = []
    for _ in range(N):
        fd = os.open('/dev/mt7921_sdr', os.O_RDWR); res = bytearray(24)
        try:
            fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5745000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate))); t = time.time()
            try:
                while time.time() < t + 4: os.write(fd, x)
            except BrokenPipeError: pass
            try: fcntl.ioctl(fd, T.TX_STOP, res, True)
            except OSError: pass
        finally: os.close(fd)
        ends.append(struct.unpack(T.RES, res)[1])
        if ends[-1] != 3: continue
        w = np.array([phy(LOG + 4 * i) for i in range(4096)], dtype=np.uint32); p = round(32768e6 / rate) / 256
        if mode == 'slack': E.append(-w.astype(np.int32)[64:] / 256)
        else: e = (w - w[0]).astype(np.int32) - np.arange(4096) * p; E.append((e - np.percentile(e[64:], 5))[64:])
    if not E: print(c, 'ended', ends, flush=True); continue
    e = np.concatenate(E); g = lambda x: f'{x}:{100 * np.mean(e > x):.2f}'
    print(f'{c:34s} {len(E)} blocks; ' + (f'usual slack {-np.median(e):.1f} cycles; ' if mode == 'slack' else '') + f'% late by more than ' + ' '.join(g(v) for v in ((0, 2, 4, 8, 12, 20, 40) if mode == 'slack' else (2, 4, 7, 10, 14, 20, 30))) + f'; worst {e.max():.0f}; mean square {np.mean(np.maximum(e, 0) ** 2):.2f}', flush=True)
[put(n, v) for n, v in STD.items()]
