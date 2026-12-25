# When does the card take each sample? A test build (DP_TIMING) notes the cycle counter after every store for one block of 4096, with the feeder running, and
# leaves the list in SYSRAM. TRANSMITTER OFF: needs SDR mode without SDR_TX. Prints lateness against an exact clock, by place in the block.
#   python3 -I timing.py TOOLS_DIR OUT.npz D:RATE[:CHUNK[:PACE[:BATCH]]] ...
import fcntl, os, struct, sys, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
DBG = '/sys/kernel/debug/mt7921_sdr/'; BUS = 0x81026004; LOG = 0x00403c00
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
def phy(a, clr=0, val=0):
    with open(DBG + 'phy', 'w') as f: f.write(f'{a:x} {clr:x} {val:x}')
    return int(open(DBG + 'phy').read().split()[1], 16)
os.sched_setaffinity(0, T.quiet_cpus()); open(DBG + 'tx_dry', 'w').write('Y'); open(DBG + 'dplay_pace', 'w').write('200'); x = np.random.default_rng(1).integers(-9000, 9000, 1 << 17, dtype=np.int16).tobytes(); R = {}
if phy(BUS) >> 2 & 63 != 4: sys.exit('bus divider')
try:
    for a in sys.argv[3:]:
        d, rate, *c = a.split(':'); d = int(d); rate = float(rate) * 1e6; pace = c[1] if len(c) > 1 else '200'; os.path.exists(DBG + 'dplay_batch') and open(DBG + 'dplay_batch', 'w').write(c[2] if len(c) > 2 else '1'); c = int(c[0]) if c else 8; open(DBG + 'dplay_pace', 'w').write(pace)
        if d not in (1, 2, 3, 4): sys.exit('no OK for that')
        open(DBG + 'dplay_chunk', 'w').write(str(c)); phy(BUS, 0xfc, d << 2); fd = os.open('/dev/mt7921_sdr', os.O_RDWR); res = bytearray(24)
        try:
            fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate))); t = time.time()
            try:
                while time.time() < t + 4: v = memoryview(x); [v := v[os.write(fd, v):] for _ in range(99) if len(v)]
            except BrokenPipeError: pass
            try: fcntl.ioctl(fd, T.TX_STOP, res, True)
            except OSError: pass
        finally: os.close(fd); phy(BUS, 0xfc, 4 << 2)
        w = np.array([phy(LOG + 4 * k) for k in range(4096)], dtype=np.uint32); p = round(32768e6 / rate) / 256; R['raw' + a] = w; e = (np.unwrap((w & 0xffff).astype(float), period=65536) if os.environ.get('W') else (w - w[0]).astype(np.int32)); e = -w.astype(np.int32) / 256 + np.arange(4096) * p if os.environ.get('W') == '3' else e; e = e - e[0] - np.arange(4096) * p; e -= np.median(e); R[a] = e; m = e[64:]
        print(f'{a}: end {struct.unpack(T.RES, res)[1]}; T {p:.2f} cycles; from sample 64 on: {m.std():.2f} cycles rms, {m.min():+.1f}..{m.max():+.1f}, over 3 cycles off {np.mean(np.abs(m) > 3) * 100:.2f} %; first 64: {e[:64].std():.2f} rms, worst {e[:64].max():+.1f}')
        if os.environ.get('BRIEF'): h = np.histogram(m, [-99, -1, 1, 3, 6, 10, 15, 999])[0] / len(m) * 100; print('   % of samples off by <-1, +-1, 1-3, 3-6, 6-10, 10-15, >15 cycles:', ' '.join(f'{v:.1f}' for v in h), flush=True); continue
        print('   first 64:', ' '.join(f'{v:+.0f}' for v in e[:64])); print('   spread by 512:', ' '.join(f'{e[k:k + 512].std():.2f}' for k in range(0, 4096, 512)), flush=True)
finally: phy(BUS, 0xfc, 4 << 2); open(DBG + 'tx_dry', 'w').write('N'); print(f'end: reg {phy(BUS):08x}')
np.savez(sys.argv[2], **R)
