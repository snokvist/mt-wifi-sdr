# mt-wifi-sdr evidence: how late the stream's feeder may come at each rate, with NOTHING ON AIR (SDR mode up without SDR_TX, debugfs tx_dry=Y).
#   sudo python3 -I hold.py
# A program at a higher real-time priority takes the feeder's CPU for some ms, 20 times in a stream; end 4: the ring ran empty. Random samples: at the end the driver
# compares the sum of the words played with what it sent ("did not play what it was sent" in the kernel log). And packets with pauses at 2.5 and 1 MS/s.
import fcntl, importlib.util, os, random, struct, subprocess, sys, threading, time
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR_TX=1: not started')
open('/sys/kernel/debug/mt7921_sdr/tx_dry', 'w').write('Y')
if open('/sys/kernel/debug/mt7921_sdr/tx_dry').read().strip() != 'Y': sys.exit('not dry')
m = importlib.util.spec_from_file_location('t', os.path.dirname(os.path.abspath(__file__)) + '/../../tools/sdr_tx.py'); T = importlib.util.module_from_spec(m); m.loader.exec_module(T)
good = T.quiet_cpus(); hold_on, rest = good[-1], good[:-1]; os.sched_setaffinity(0, good); bad = 0
pool = random.Random(1).randbytes(4 * 262144)
wrong = lambda: subprocess.run(['dmesg'], capture_output=True, text=True).stdout.count('did not play what it was sent')
def start(rate):
    fd = os.open('/dev/mt7921_sdr', os.O_RDWR); fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, T.TX_START, struct.pack('<I', int(rate))); return fd
def stop(fd): a = bytearray(24); fcntl.ioctl(fd, T.TX_STOP, a, True); os.close(fd); return struct.unpack(T.RES, a)      # samples, end, gaps, late, ring_low
def check(name, ok, *a): global bad; bad += not ok; print(time.strftime('%T'), 'ok  ' if ok else 'FAIL', name, *a, flush=True)
def held(rate, ms, times=20):
    fd = start(rate); tid = subprocess.run(['pgrep', '-x', 'sdr_tx'], capture_output=True, text=True).stdout.split()[0]; subprocess.run(['taskset', '-pc', str(hold_on), tid], capture_output=True, check=True)
    quit = threading.Event(); n = [0]
    def writer():
        os.sched_setaffinity(0, rest)
        while not quit.is_set():
            try: n[0] += os.write(fd, pool[:4 * 8192]) // 4
            except BrokenPipeError: return
    w = threading.Thread(target=writer); w.start(); time.sleep(.3); longest = 0
    os.sched_setaffinity(0, rest[:1]); os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(90))
    for _ in range(times):
        time.sleep(.06); os.sched_setaffinity(0, [hold_on]); t = time.monotonic()
        while time.monotonic() < t + ms / 1e3: pass
        longest = max(longest, time.monotonic() - t); os.sched_setaffinity(0, rest[:1])
    os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0)); quit.set(); w.join(); os.sched_setaffinity(0, good); return stop(fd), n[0], longest * 1e3
before = wrong()
for rate in (5e6, 2.5e6, 1e6):
    for ms in (2.4, 3, 4, 6, 8, 12, 20):
        (s, end, gaps, late, low), n, longest = held(rate, ms); ok = end == 1 and s == n and gaps == 0
        if ms <= 3: check(f'{rate / 1e6:g} MS/s, feeder held up for {ms} ms, 20 times', ok, f'end {end}, {s} of {n} samples, {gaps} gaps, ring low {low}, longest {longest:.2f} ms')
        else: print(f'         {rate / 1e6:g} MS/s, {ms} ms: end {end}, ring low {low}', flush=True)
        if end == 4: break
rnd = random.Random(2)
for rate in (2.5e6, 1e6):
    fd = start(rate); n = k = 0; t = time.time() + 15
    while time.time() < t:
        m = rnd.choice((rnd.randint(1, 3000), rnd.randint(1, 60000))); o = rnd.randint(0, 100000); os.write(fd, pool[4 * o:4 * (o + m)]); n += m; k += 1; time.sleep(m / rate + rnd.uniform(.04, .08))
    s, end, gaps, late, low = stop(fd); check(f'{rate / 1e6:g} MS/s, {k} packets with pauses', end == 1 and s == n and gaps == k - 1, f'end {end}, {s} of {n} samples, {gaps} gaps, ring low {low}')
check('the card played what it was sent', wrong() == before)
print('all pass' if not bad else f'{bad} FAILED'); sys.exit(bool(bad))
