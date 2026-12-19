# mt-wifi-sdr evidence: the transmit stream (MT7921_SDR_TX_START, write(), TX_STOP) with the transmitter off (debugfs tx_dry).
# Every sample is checked: the sum of the words the program played against the sum of what was written, plus silence.
#   sudo python3 -I txdry.py TOOLS_DIR [LONG_S [PACKET_S]]
import errno, fcntl, os, random, select, signal, struct, subprocess, sys, threading, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
LONG, PACK = (float(x) for x in (sys.argv[2:4] + ['900', '60'][len(sys.argv[2:4]):]))
DEV, DBG, M32 = '/dev/mt7921_sdr', '/sys/kernel/debug/mt7921_sdr/', 0xffffffff
START, TUNE, GAIN, INFO, STOP, CHAIN = 0x40085301, 0x40085305, 0x40105304, 0x80385303, 0x5302, 0x40045306
NULL = (-1024 & 0xfff) | (-2 & 0xfff) << 16
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
bad = 0
def check(name, ok, msg=''):
    global bad
    bad += not ok; print(f'{time.strftime("%T")} {"ok  " if ok else "FAIL"} {name}: {msg}', flush=True)
def words(a):                                           # the driver's sdr_tx_word()
    i, q = a[::2].astype(np.int64), a[1::2].astype(np.int64)
    q = (q * 15729 + i * 164 + (1 << 19)) >> 20; i = (i + 32) >> 6
    return ((i - 1024) & 0xfff) | ((q - 2) & 0xfff) << 16
def phy(addr):
    with open(DBG + 'phy', 'w') as f: f.write(f'{addr:x} 0 0')
    return int(open(DBG + 'phy').read().split()[1], 16)
def err(f, *a):
    try: f(*a); return 0
    except OSError as e: return e.errno
rng = np.random.default_rng(1)
def packet(n):
    a = rng.integers(-32768, 32768, 2 * n, dtype=np.int16); return a.tobytes(), int(words(a).sum()) & M32
pool = [packet(65536) for _ in range(16)]
fd = None
def up(rate):
    global fd
    fd = os.open(DEV, os.O_RDWR); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate)))
def down():
    """result, errno, and the program's own count and sum"""
    global fd
    a = bytearray(24); e = err(fcntl.ioctl, fd, T.TX_STOP, a, True); r = dict(zip(('samples', 'end', 'gaps', 'late', 'ring_low'), struct.unpack(T.RES, a)))
    r.update(played=phy(0x407f80), sum=phy(0x407fac)); os.close(fd); fd = None
    return r, e
def right(r, n, total): return r['samples'] == n and r['end'] == 1 and r['sum'] == (total + (r['played'] - n) * NULL) & M32
def put(b):
    v = memoryview(b)
    while v: v = v[os.write(fd, v):]

# refusals
fd = os.open(DEV, os.O_RDWR)
open(DBG + 'tx_dry', 'w').write('N'); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5805000000))
go = lambda r: err(fcntl.ioctl, fd, T.TX_START, struct.pack('<I', r))
check('refused without sdr_tx', go(5000000) == errno.EPERM)
open(DBG + 'tx_dry', 'w').write('Y')
check('refused: rates', go(49999) == go(5850001) == errno.EINVAL)
fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5500000000)); check('refused: not 5805 MHz', go(5000000) == errno.ERANGE)
check('write and TX_STOP without a stream', err(os.write, fd, bytes(64)) == errno.EPIPE == err(fcntl.ioctl, fd, T.TX_STOP, bytearray(24), True))
os.close(fd)

# short streams
for rate, n in ((5e6, 80), (1e6, 16), (5.3e6, 80), (5e4, 1)):
    up(rate); tot = 0
    for k in range(n): put(pool[k % 16][0]); tot += pool[k % 16][1]
    r, e = down(); check(f'continuous, {n * 65536} samples at {rate:.0f}/s', right(r, n * 65536, tot) and r['gaps'] == 0 and not e, r)
up(5e6); r, e = down(); check('nothing written', r['samples'] == 0 and r['end'] == 1 and not e, r)
big = b''.join(p[0] for p in pool) * 4; up(5e6); t = time.time(); put(big); r, e = down()
check('one write of 4194304 samples', right(r, 4194304, 4 * sum(p[1] for p in pool)) and r['gaps'] == 0, f'{r} {time.time() - t:.2f} s')
up(5e6); b = [err(fcntl.ioctl, fd, c, a) for c, a in ((START, struct.pack('<II', 40, 5805)), (TUNE, struct.pack('<Q', 5805000000)), (GAIN, bytes(16)), (CHAIN, bytes(4)), (T.TX_START, struct.pack('<I', 5000000)))]
i = err(fcntl.ioctl, fd, INFO, bytes(56)); w = len(select.select([], [fd], [], 1)[1]); put(pool[0][0]); r, e = down()
check('busy for the receiver meanwhile; INFO and poll work', b == [errno.EBUSY] * 5 and i == 0 and w == 1 and right(r, 65536, pool[0][1]), f'{b} {i} {w} {r}')

# the sender is killed, in mid stream and while the rest is sent
for rate, wait, name in ((5e6, 1.0, 'in mid stream'), (5e4, 2.0, 'with 5 s waiting')):
    p = subprocess.Popen([sys.executable, '-I', sys.argv[1] + '/sdr_tx.py', '-', str(rate), '0'], stdin=open('/dev/zero'), stdout=subprocess.DEVNULL)
    time.sleep(wait); alive = p.poll() is None; p.kill(); t = time.time(); p.wait(); t = time.time() - t
    up(5e6); put(pool[1][0]); r, e = down(); check(f'sender killed {name}, next stream', alive and right(r, 65536, pool[1][1]) and t < 1.5, f'gone after {t * 1e3:.0f} ms; {r}')

# closed, or stopped with a signal waiting, right after the start: the feeder may not have run yet
for k in range(60): up(random.choice((5e6, 5e4))); os.close(fd)
signal.signal(signal.SIGALRM, signal.SIG_DFL)
code = f"import sys,fcntl,os,signal,struct;sys.path.insert(0,{sys.argv[1]!r});import sdr_tx as T;fd=os.open({DEV!r},2);fcntl.ioctl(fd,{TUNE},struct.pack('<Q',5805000000));signal.setitimer(signal.ITIMER_REAL,float(sys.argv[1]));fcntl.ioctl(fd,T.TX_START,struct.pack('<I',50000));fcntl.ioctl(fd,T.TX_STOP,bytearray(24),True)"
c = [subprocess.run([sys.executable, '-I', '-c', code, str(.001 * k + .0005)], capture_output=True).returncode for k in range(30)]
up(5e6); put(pool[2][0]); r, e = down(); check('90 streams ended right after the start, next stream', right(r, 65536, pool[2][1]) and not e, f'killed by the alarm {c.count(-signal.SIGALRM)} of 30; {r}')

# a write() that still waits when its stream is stopped and another one started
up(5e6); got = []; h = threading.Thread(target=lambda f: got.append(os.write(f, big)), args=(fd,)); h.start(); time.sleep(.1)
a = bytearray(24); fcntl.ioctl(fd, T.TX_STOP, a, True); n1 = struct.unpack(T.RES, a)[0]; fcntl.ioctl(fd, T.TX_START, struct.pack('<I', 5000000)); h.join(); r, e = down()
check('a waiting write() does not go on into the next stream', got[0] == n1 * 4 < len(big) and r['samples'] == 0 and r['end'] == 1, f'{got[0] // 4} taken, {n1} sent; {r}')

# the feeder is kept off its CPU for 40 ms: the card has to end by itself
up(5e6); pid = subprocess.run(['pgrep', '-x', 'sdr_tx'], capture_output=True, text=True).stdout.split()
subprocess.run(['taskset', '-pc', '11', pid[0]], capture_output=True)
for k in range(8): put(pool[k][0])
subprocess.run(['taskset', '-c', '11', 'chrt', '-f', '90', sys.executable, '-I', '-c', 'import time\nt=time.monotonic()+.04\nwhile time.monotonic()<t: pass'])
e = 0
for k in range(40):
    e = err(put, pool[0][0])
    if e: break
r, e2 = down(); check('feeder held up for 40 ms', e == errno.EPIPE and r['end'] == 4 and r['ring_low'] == 0 and not e2, f'write: errno {e}; {r}')

# the tool starts again after that; the feeder runs where the caller may
HOLD = ['taskset', '-c', '11', 'chrt', '-f', '90', sys.executable, '-I', '-c', 'import time\nt=time.monotonic()+.04\nwhile time.monotonic()<t: pass']
def src():
    for k in range(200):
        if k in (60, 120): where.append(subprocess.run(['taskset', '-pc', subprocess.run(['pgrep', '-x', 'sdr_tx'], capture_output=True, text=True).stdout.split()[0]], capture_output=True, text=True).stdout.split()[-1]); subprocess.run(HOLD)
        yield pool[k % 16][0]
where = []; cpus = os.sched_getaffinity(0); os.sched_setaffinity(0, {11}); r = T.stream(src(), 5e6); os.sched_setaffinity(0, cpus)
check('held up twice, the tool goes on', r['cuts'] == 2 and r['end'] == 1 and not r['errno'] and 190 * 65536 < r['samples'] <= 200 * 65536 and where == ['11', '11'], f'{r}, feeder on CPU {where}')

# nothing written for a while
up(5e6); put(pool[3][0]); time.sleep(9); put(pool[4][0]); time.sleep(10.5); e = err(put, pool[0][0]); r, e2 = down()
check('a pause of 9 s is fine, one of 10 s ends the stream', e == errno.EPIPE and not e2 and r['end'] == 6 and r['samples'] == 131072 and r['gaps'] == 1, r)

# packets with gaps
def packets(secs, pause, name, gaps):
    up(5e6); tot = n = k = 0; t = time.time() + secs
    while time.time() < t:
        m = random.choice((random.randint(1, 3000), random.randint(1, 131072))); b, s = packet(m); put(b); tot += s; n += m; k += 1
        if pause: time.sleep(m / 5e6 + random.uniform(.012, .05))
    r, e = down(); check(f'{name}: {k} packets', right(r, n, tot) and not e and gaps(r['gaps'], k), r)
random.seed(2); packets(PACK, True, 'packets with pauses', lambda g, k: g == k - 1)

# the highest rate, for the record
up(5.85e6); tot = k = e = 0; t0 = time.time()
while time.time() < t0 + 30 and not e: e = err(put, pool[k % 16][0]); tot += pool[k % 16][1]; k += 1
r, e = down(); check('continuous for 30 s at 5850000/s', r['end'] in (1, 3), r)

# long
up(5e6); tot = k = 0; t0 = time.time()
while time.time() < t0 + LONG: put(pool[k % 16][0]); tot += pool[k % 16][1]; k += 1
r, e = down(); check(f'continuous for {LONG:.0f} s', right(r, k * 65536, tot) and r['gaps'] == 0 and not e, f'{r} {k * 65536 / (time.time() - t0) / 1e6:.3f} MS/s')

# single bursts, and receiving afterwards
for rate, n in ((5e6, 16), (1e6, 3)):
    r = T.burst(b''.join(p[0] for p in pool[:n]), rate); check(f'single burst, {n * 65536} samples at {rate:.0f}/s', r['played'] == n * 65536 and r['end'] == 1 and not r['errno'] and phy(0x407fac) == sum(p[1] for p in pool[:n]) & M32, r)
r = T.burst(bytes(4 * 41000000), 5e6); check('single burst over 8 s refused', r['errno'] == errno.EINVAL, r)
w = np.concatenate([words(np.frombuffer(p[0], np.int16)) for p in pool]).astype('<u4')
with open(DBG + 'play', 'wb', buffering=0) as f: f.write(struct.pack('<4I', 0x44594c50, round(128e6 * 256 / 5e6), 1000000, NULL) + w.tobytes())
p = list(map(int, open(DBG + 'play').read().split())); check('old play path, tone off', p[0] == len(w) and p[2] == 1 and p[5] == int(w.sum()) & M32, p)
fd = os.open(DEV, os.O_RDWR); fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2)); fcntl.ioctl(fd, START, struct.pack('<II', 40, 5500)); n = 0; t = time.time()
while time.time() < t + 2: n += len(os.read(fd, 1 << 20))
i = struct.unpack('<QQQ8I', fcntl.ioctl(fd, INFO, bytes(56))); fcntl.ioctl(fd, STOP); os.close(fd)
check('receiving afterwards, both chains, 40 MS/s', i[2] == i[3] == i[4] == 0 and n > 600e6, f'{n / 1e6:.0f} MB in 2 s, drops {i[2]}, gaps {i[3]}/{i[4]}')
open(DBG + 'tx_dry', 'w').write('N')
print('FAILED' if bad else 'all pass'); sys.exit(bad > 0)
