# Transmit stream with the transmitter off (debugfs tx_dry) at several bus clocks: how fast does it go? Every sample is checked by the
# sum of the words played. The driver is main with its rate limit raised to 16 MS/s (stream.patch), loaded WITHOUT SDR_TX=1.
#   python3 -I stream.py TOOLS_DIR SECONDS D:RATE,RATE,...[:LONG_S] | pPACE | cWORDS | bMESSAGES ...      bus 960 / (D + 2) MHz, MS/s; LONG_S: the best rate again
import errno, fcntl, os, struct, subprocess, sys, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
SEC = float(sys.argv[2]); DEV, DBG, M32 = '/dev/mt7921_sdr', '/sys/kernel/debug/mt7921_sdr/', 0xffffffff
NULL = (-1024 & 0xfff) | (-2 & 0xfff) << 16; BUS, METER = 0x81026004, 0x80020100
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
def say(*a): print(time.strftime("%T"), *a, flush=True); os.sync()
def phy(addr, clear=0, set_=0):
    with open(DBG + 'phy', 'w') as f: f.write(f'{addr:x} {clear:x} {set_:x}')
    return int(open(DBG + 'phy').read().split()[1], 16)
def meter():
    phy(METER, M32); phy(METER, 0, 1 << 20); phy(METER, 0, 1 << 27); phy(METER, 0, 1 << 23)
    for _ in range(5):
        v = phy(METER)
        if v >> 16 & 1: break
    phy(METER, M32); return (v & 0xffff) * .032768 if v >> 16 & 1 else float('nan')
def words(a):                                           # the driver's sdr_tx_word() at 5805 MHz
    i, q = a[::2].astype(np.int64), a[1::2].astype(np.int64)
    q = (q * 15729 + i * 164 + (1 << 19)) >> 20; i = (i + 32) >> 6
    return ((i - 1024) & 0xfff) | ((q - 2) & 0xfff) << 16
rng = np.random.default_rng(1); pool = []
for _ in range(16):
    a = rng.integers(-32768, 32768, 131072, dtype=np.int16); pool.append((a.tobytes(), int(words(a).sum()) & M32))
ring = words(np.frombuffer(pool[0][0], np.int16))[:24576].astype('<u4').tobytes()

def free():
    """The program's loop as fast as it goes: one ring repeated, no transfers, asked for 16 MS/s"""
    with open(DBG + 'play', 'wb', buffering=0) as f: f.write(struct.pack('<4I', 0x4c594c50, 2048, 130000, NULL) + ring)
    p = list(map(int, open(DBG + 'play').read().split())); return p[0] / p[1], p[2]

def stream(rate, secs):
    fd = os.open(DEV, os.O_RDWR); k = tot = e = 0; res = bytearray(24); cpu = 0
    try:
        fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate * 1e6))); t0 = time.time()
        pid = subprocess.run(['pgrep', '-x', 'sdr_tx'], capture_output=True, text=True).stdout.split()
        prof = subprocess.Popen(['perf', 'record', '-q', '-F', '4000', '-g', '-t', pid[0], '-o', f"{os.environ['PERF']}.{len(os.listdir(os.path.dirname(os.environ['PERF'])))}", '--', 'sleep', str(secs - 1)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if os.environ.get('PERF') and pid else None
        while time.time() < t0 + secs and not e:
            b, s = pool[k % 16]; v = memoryview(b)
            try:
                while v: v = v[os.write(fd, v):]
                tot += s; k += 1
            except OSError as x: e = x.errno
        if prof: prof.wait()
        try: st = open(f'/proc/{pid[0]}/stat').read().rsplit(')', 1)[1].split(); cpu = (int(st[11]) + int(st[12])) / (time.time() - t0)
        except (OSError, IndexError): pass
        try: fcntl.ioctl(fd, T.TX_STOP, res, True)
        except OSError as x: e = e or x.errno
        dt = time.time() - t0; r = dict(zip(('samples', 'end', 'gaps', 'late', 'ring_low'), struct.unpack(T.RES, res)))
        played, total, worst = phy(0x407f80), phy(0x407fac), phy(0x407fa0) / 256
    finally: os.close(fd)
    n = k * 65536; full = r['samples'] == n and r['end'] == 1 and total == (tot + (played - n) * NULL) & M32
    ok = full and not e and r['gaps'] == 0
    say(f"  {rate:5.2f} MS/s {'ok  ' if ok else 'FAIL'} {n / dt / 1e6:5.2f} measured, {n / 1e6:6.1f} M samples, late {r['late']} ({1e6 * r['late'] / max(played, 1):.1f} ppm), worst {worst / 128:.2f} us, "
        f"end {r['end']}, gaps {r['gaps']}, ring low {r['ring_low']}, sum {'right' if full else 'WRONG/short'}, feeder CPU {cpu:.0f} %{', errno ' + errno.errorcode[e] if e else ''}")
    return ok, r['late'] / max(played, 1)

os.sched_setaffinity(0, T.quiet_cpus()); say('CPUs', sorted(os.sched_getaffinity(0)))
bus0 = phy(BUS)
if bus0 >> 2 & 63 != 4: sys.exit(f'unexpected {bus0:08x}')
open(DBG + 'tx_dry', 'w').write('Y')
try:
    for a in sys.argv[3:]:
        if a[0] == 'p': open(DBG + 'dplay_pace', 'w').write(a[1:]); say('--- feeder pace', a[1:], '%'); continue
        if a[0] == 'b': open(DBG + 'dplay_batch', 'w').write(a[1:]); say('--- messages a doorbell', a[1:]); continue
        if a[0] == 'c': open(DBG + 'dplay_chunk', 'w').write(a[1:]); say('--- words a message', a[1:]); continue
        d, rates, *long = a.split(':'); d = int(d)
        if d not in (1, 2, 3, 4): sys.exit('no OK for that')
        say(f'--- setting bus D = {d}, {960 / (d + 2):.0f} MHz'); phy(BUS, 0xfc, d << 2)
        say(f'reg {phy(BUS):08x}, meter {meter():.2f} MHz')
        f = [free() for _ in range(3)]; say('  loop unpaced:', ', '.join(f'{r:.3f} MS/s (end {e})' for r, e in f)); best = 0
        for r in map(float, rates.split(',')):
            ok, late = stream(r, SEC)
            if ok and late < 1e-3: best = r
            if not ok or late > .05: break
        if long and best: say(f'  best with under 1000 ppm late: {best}; again, longer'); stream(best, float(long[0]))
        phy(BUS, 0xfc, 4 << 2); say(f'back: reg {phy(BUS):08x}, meter {meter():.2f} MHz')
finally:
    phy(BUS, 0xfc, 4 << 2); open(DBG + 'tx_dry', 'w').write('N'); say(f'end: reg {phy(BUS):08x}')
