# The new play loop and sdr_tx_fast in the driver, TRANSMITTER OFF (debugfs tx_dry, SDR mode without SDR_TX): rates, limits, bursts, a sender that is
# killed, a long stream; after each the tone must be off and the bus clock at 160 MHz. The driver compares the sum of what was played itself.
#   sudo python3 -I check.py TOOLS_DIR LONG_SECONDS
import errno, fcntl, os, re, signal, struct, subprocess, sys, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
LONG = int(sys.argv[2]); DBG, PAR = '/sys/kernel/debug/mt7921_sdr/', '/sys/module/mt7921e/parameters/'; bad = 0
if open(PAR + 'sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
fast = open(PAR + 'sdr_tx_fast').read().strip() == 'Y'; open(DBG + 'tx_dry', 'w').write('Y'); os.sched_setaffinity(0, T.quiet_cpus())
X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes()
def phy(a):
    with open(DBG + 'phy', 'w') as f: f.write(f'{a:x} 0 0')
    return int(open(DBG + 'phy').read().split()[1], 16)
def check(ok, *a):
    global bad; time.sleep(.05); v, g = phy(0x81026004), phy(0x8308fc00); ok = ok and v >> 2 & 63 == 4 and not g >> 30 & 1; bad += not ok; print(time.strftime('%T'), 'ok  ' if ok else 'FAIL', *a, f'; bus register {v:08x}, tone {"on" if g >> 30 & 1 else "off"}', flush=True)
def stream(rate, secs):
    n = int(rate * secs) * 4; t = time.time(); c = time.process_time(); r = T.stream((X[:min(len(X), n - k)] for k in range(0, n, len(X))), rate); return r, r['samples'] == n // 4 and r['end'] == 1 and not (r['gaps'] or r['cuts'] or r['errno'])
def refused(rate):
    for f in (lambda: T.stream(iter([X]), rate), lambda: T.burst(X, rate)):
        try: r = f(); e = r['errno']
        except OSError as x: e = x.errno
        if e != errno.EINVAL: return False
    return True
print('sdr_tx_fast', 'on' if fast else 'off', flush=True); top = 7.53e6 if fast else 5.85e6
for rate in (50e3, 1e6, 2.5e6, 4e6, 5e6, 5.85e6) + ((6.5e6, 7.5e6, 7.53e6) if fast else ()): r, ok = stream(rate, 3); check(ok and r['late'] == 0, f'stream {rate / 1e6} MS/s', r)
for rate in (top + 1e4, 16e6, 49999): check(refused(rate), f'{rate / 1e6} MS/s refused')
if fast:
    try: e = T.burst(X, 7.5e6)['errno']
    except OSError as x: e = x.errno
    check(e == errno.EINVAL, 'burst at 7.5 MS/s refused')
for rate, s in ((5e6, 2), (5.85e6, 8), (1e6, .00002), (5e6, .000819), (5e6, .000826)): d = X * int(rate * s * 4 / len(X) + 1); d = d[:int(rate * s) * 4]; r = T.burst(d, rate); check(r['played'] == len(d) // 4 and r['end'] == 1 and not r['errno'], f'burst of {len(d) // 4} at {rate / 1e6} MS/s', r)
for how in (signal.SIGKILL, signal.SIGINT):
    p = subprocess.Popen([sys.executable, '-I', sys.argv[1] + '/sdr_tx.py', '-', str(top), '0'], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); t = time.time()
    try:
        while time.time() < t + 2: p.stdin.write(X); p.stdin.flush()
    except BrokenPipeError: pass
    p.send_signal(how); p.wait(); time.sleep(.3); check(True, f'sender ended by {how.name} after 2 s')
# a stream left alone ends by itself after 10 s: the bus must be back then, not only at TX_STOP (the driver's debug messages tell; debugfs is closed to us meanwhile)
if fast:
    open('/sys/kernel/debug/dynamic_debug/control', 'w').write('func sdr_tx_bus +p'); fd = os.open(T.DEV if hasattr(T, 'DEV') else '/dev/mt7921_sdr', os.O_RDWR); t0 = time.clock_gettime(time.CLOCK_MONOTONIC)
    fcntl.ioctl(fd, T.TX_START, struct.pack('<I', 7500000)); os.write(fd, X[:1 << 18]); time.sleep(11)
    log = [l for l in subprocess.run(['dmesg'], capture_output=True, text=True).stdout.splitlines() if 'bus clock register' in l and float(re.search(r'[0-9.]+', l)[0]) > t0 - .1]; os.close(fd)
    check(len(log) == 2 and '320 MHz wanted' in log[0] and int(log[0].split('register ')[1][:8], 16) >> 2 & 63 == 1 and '160 MHz wanted' in log[1] and int(log[1].split('register ')[1][:8], 16) >> 2 & 63 == 4, 'stream without data for 11 s, before TX_STOP:', [l.split('sdr: ')[1] for l in log])
# other programs on every CPU, at the lowest priority: must not make the feeder run dry (before sdr_dplay_wide: 10 cuts in 11 s at 7.5 MS/s, load.txt)
hogs = [subprocess.Popen(['nice', '-n', '19', sys.executable, '-I', '-c', 'while 1: pass'], preexec_fn=lambda c=c: os.sched_setaffinity(0, {c})) for c in range(os.cpu_count())]
try: r, ok = stream(top, 20)
finally: [(h.kill(), h.wait()) for h in hogs]
check(ok, f'20 s at {top / 1e6} MS/s with load on all CPUs', r)
if LONG: r, ok = stream(7.5e6 if fast else 5e6, LONG); check(ok, f'{LONG} s at {7.5 if fast else 5} MS/s', r)
open(DBG + 'tx_dry', 'w').write('N'); print('FAILED' if bad else 'all ok'); sys.exit(bad > 0)
