# streams with the transmitter off, with and without other programs on every CPU: does the feeder run dry?   sudo python3 -I load.py TOOLS SECONDS
import os, re, subprocess, sys, threading, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
S = float(sys.argv[2]); DBG = '/sys/kernel/debug/mt7921_sdr/'
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
open(DBG + 'tx_dry', 'w').write('Y'); allc = os.sched_getaffinity(0); os.sched_setaffinity(0, T.quiet_cpus()); X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes()
def cpu():     # CPU seconds of the feeder thread
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                if open(f'/proc/{p}/comm').read().strip() == 'sdr_tx': return sum(map(int, open(f'/proc/{p}/stat').read().rsplit(')', 1)[1].split()[11:13])) / 100
            except OSError: pass
for rate, chunk, load in ((7.5e6, 8, 0), (7.5e6, 8, 1), (7.53e6, 8, 1)):
    open(DBG + 'dplay_chunk', 'w').write(str(chunk)); hogs = [subprocess.Popen(['nice', '-n', '19', sys.executable, '-I', '-c', 'while 1: pass'], preexec_fn=lambda c=c: os.sched_setaffinity(0, {c})) for c in allc] if load else []
    use = []
    def look():
        time.sleep(1); a = cpu(); t = time.time(); time.sleep(S / 2); b = cpu(); use.append((b - a) / (time.time() - t) if a is not None and b is not None and b >= a else float('nan'))
    th = threading.Thread(target=look); th.start(); n = int(rate * S) * 4
    try: r = T.stream((X[:min(len(X), n - k)] for k in range(0, n, len(X))), rate)
    finally: [(h.kill(), h.wait()) for h in hogs]
    th.join(); print(f'{rate / 1e6} MS/s, {chunk} words, {"load on all CPUs" if load else "no load"}: cuts {r["cuts"]}, gaps {r["gaps"]}, ring low {r["ring_low"]}, late {r["late"]}, feeder {100 * use[0]:.0f} % of a CPU', flush=True)
open(DBG + 'dplay_chunk', 'w').write('8'); open(DBG + 'tx_dry', 'w').write('N')
