# mt-wifi-sdr evidence: the transmit channels 2422, 2437 and 2452 MHz, and 5745 to 5825 MHz, with the transmitter off (debugfs tx_dry): tuned, streamed, burst and switched off on each, every
# other frequency refused. It can't show the signal itself.   SDR mode up WITHOUT SDR_TX, then  sudo python3 -I dry2g.py TOOLS_DIR
import errno, fcntl, os, struct, sys, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
DEV, DBG, M32, OK = '/dev/mt7921_sdr', '/sys/kernel/debug/mt7921_sdr/', 0xffffffff, (2422, 2437, 2452, 5745, 5765, 5785, 5805, 5825)
REGS = (0x820e3000, 0x8300c000, 0x8301c000, 0x830ad4d0, 0x830ad4d8, 0x8300c508, 0x8301c508, 0x8308fc00, 0x8308fc08, 0x8308fc0c, 0x8300d008, 0x8301d008, 0x83080004, 0x83080008,
        0x83090004, 0x83090008, 0x8308fc20, 0x8309fc20, 0x83080014)                  # all the driver writes for a transmission
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
bad = 0
def check(name, ok, msg=''):
    global bad
    bad += not ok; print(f'{time.strftime("%T")} {"ok  " if ok else "FAIL"} {name}{": " if msg else ""}{msg}', flush=True)
def words(a, m):                                        # the driver's sdr_tx_word(), with the null and the correction of the band
    i, q = a[::2].astype(np.int64), a[1::2].astype(np.int64); i0, q0, qq, qi = (-1045, -16, 16938, 46) if m < 3000 else (-1024, -2, 15729, 164)
    q = (q * qq + i * qi + (1 << 19)) >> 20; i = (i + 32) >> 6
    return ((i + i0) & 0xfff) | ((q + q0) & 0xfff) << 16
def reg(name, what):
    with open(DBG + name, 'w') as f: f.write(what)
    return open(DBG + name).read().split()
phy = lambda a: int(reg('phy', f'{a:x} 0 0')[1], 16)
def err(f, *a):
    try: f(*a); return 0
    except OSError as e: return e.errno
fd = os.open(DEV, os.O_RDWR); tune = lambda mhz, off=0: fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', mhz * 1000000 + off)); start = lambda r: err(fcntl.ioctl, fd, T.TX_START, struct.pack('<I', r))
open(DBG + 'tx_dry', 'w').write('N')
for m in OK: tune(m); check(f'{m} MHz refused without sdr_tx', start(5000000) == errno.EPERM)
open(DBG + 'tx_dry', 'w').write('Y')
a = np.random.default_rng(1).integers(-32768, 32768, 2 * 65536, dtype=np.int16); data = a.tobytes(); idle = None
for m in (2422, 5805, 2437, 5825, 2452, 2437, 5745):                                   # across the bands and within them
    tune(m); check(f'{m} MHz tuned', int(reg('rf', '1 184')[-1], 16) == m * 1000, 'the synthesizer register holds its frequency'); now = [phy(r) for r in REGS]; idle = idle or now; one, null = int(words(a, m).sum()), int(words(a[:2] * 0, m)[0])
    for rate, n in ((5120000, 40), (1000000, 8)):
        e = start(rate)
        for _ in range(n if not e else 0):
            v = memoryview(data)
            while v: v = v[os.write(fd, v):]
        busy = err(tune, 5805); b = bytearray(24); e = e or err(fcntl.ioctl, fd, T.TX_STOP, b, True); samples, end, gaps, late, low = struct.unpack(T.RES, b); played = phy(0x407f80)
        check(f'{m} MHz, stream at {rate}/s', not e and busy == errno.EBUSY and samples == n * 65536 and end == 1 and gaps == 0 and phy(0x407fac) == (n * one + (played - samples) * null) & M32,
              f'{samples} samples, every one played, {late} late; tuning meanwhile refused')
    after = [phy(r) for r in REGS]; check(f'{m} MHz, registers back', after == now, '' if now == idle else 'idle values other than at 2422 MHz: ' + ', '.join(f'{r:x} {a:x} -> {b:x}' for r, a, b in zip(REGS, idle, now) if a != b))
os.close(fd)
for m in OK:
    r = T.burst(data, 5000000, mhz=m); same = int(open(DBG + 'play').read().split()[5]) == int(words(a, m).sum()) & M32
    check(f'{m} MHz, single burst, with the correction of its band', r['played'] == 65536 and r['end'] == 1 and not r['errno'] and same, r)
fd = os.open(DEV, os.O_RDWR)
for m, off in [(x, 0) for x in (2390, 2402, 2412, 2417, 2427, 2432, 2442, 2447, 2457, 2462, 2472, 2484, 5180, 5500, 5720, 5725, 5744, 5746, 5755, 5800, 5806, 5824, 5845, 5850, 5955, 6145)] + [(5805, 1), (5745, -1), (2437, 1), (2422, -1)]: tune(m, off); check(f'{m + off / 1e6:.6f} MHz refused', start(5000000) == errno.ERANGE)
os.close(fd); print('all pass' if not bad else f'{bad} FAILED'); sys.exit(bad > 0)
