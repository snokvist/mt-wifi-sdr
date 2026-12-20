# mt-wifi-sdr evidence: the transmit channels 5745 to 5825 MHz with the transmitter off (debugfs tx_dry): tuned, streamed, burst and switched off on each, every
# other frequency refused. It can't show the signal itself.   SDR mode up WITHOUT SDR_TX, then  sudo python3 -I chdry.py TOOLS_DIR
import errno, fcntl, os, struct, sys, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
DEV, DBG, M32, OK = '/dev/mt7921_sdr', '/sys/kernel/debug/mt7921_sdr/', 0xffffffff, (5745, 5765, 5785, 5805, 5825)
NULL = (-1024 & 0xfff) | (-2 & 0xfff) << 16
REGS = (0x820e3000, 0x8300c000, 0x8301c000, 0x830ad4d0, 0x830ad4d8, 0x8300c508, 0x8301c508, 0x8308fc00, 0x8308fc08, 0x8308fc0c, 0x8300d008, 0x8301d008, 0x83080004, 0x83080008,
        0x83090004, 0x83090008, 0x8308fc20, 0x8309fc20, 0x83080014)                  # all the driver writes for a transmission
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
bad = 0
def check(name, ok, msg=''):
    global bad
    bad += not ok; print(f'{time.strftime("%T")} {"ok  " if ok else "FAIL"} {name}{": " if msg else ""}{msg}', flush=True)
def words(a):                                           # the driver's sdr_tx_word()
    i, q = a[::2].astype(np.int64), a[1::2].astype(np.int64)
    q = (q * 15729 + i * 164 + (1 << 19)) >> 20; i = (i + 32) >> 6
    return ((i - 1024) & 0xfff) | ((q - 2) & 0xfff) << 16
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
a = np.random.default_rng(1).integers(-32768, 32768, 2 * 65536, dtype=np.int16); data, one = a.tobytes(), int(words(a).sum()); idle = None
for m in OK + OK[::-1]:
    tune(m); check(f'{m} MHz tuned', int(reg('rf', '1 184')[-1], 16) == m * 1000, 'the synthesizer register holds its frequency'); now = [phy(r) for r in REGS]; idle = idle or now
    for rate, n in ((5120000, 40), (1000000, 8)):
        e = start(rate)
        for _ in range(n if not e else 0):
            v = memoryview(data)
            while v: v = v[os.write(fd, v):]
        busy = err(tune, 5805); b = bytearray(24); e = e or err(fcntl.ioctl, fd, T.TX_STOP, b, True); samples, end, gaps, late, low = struct.unpack(T.RES, b); played = phy(0x407f80)
        check(f'{m} MHz, stream at {rate}/s', not e and busy == errno.EBUSY and samples == n * 65536 and end == 1 and gaps == 0 and phy(0x407fac) == (n * one + (played - samples) * NULL) & M32,
              f'{samples} samples, every one played, {late} late; tuning meanwhile refused')
    check(f'{m} MHz, registers back', [phy(r) for r in REGS] == now == idle)
os.close(fd)
for m in OK: r = T.burst(data, 5000000, mhz=m); check(f'{m} MHz, single burst', r['played'] == 65536 and r['end'] == 1 and not r['errno'], r)
fd = os.open(DEV, os.O_RDWR)
for m, off in [(x, 0) for x in (2412, 2437, 5180, 5500, 5720, 5725, 5744, 5746, 5755, 5800, 5806, 5824, 5845, 5850, 5955, 6145)] + [(5805, 1), (5745, -1)]: tune(m, off); check(f'{m + off / 1e6:.6f} MHz refused', start(5000000) == errno.ERANGE)
os.close(fd); print('all pass' if not bad else f'{bad} FAILED'); sys.exit(bad > 0)
