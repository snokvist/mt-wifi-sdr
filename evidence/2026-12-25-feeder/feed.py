# Transmitter off. CPU use and margin of the feeder by group size and pace, quiet and with load on every CPU.  sudo python3 -I feed.py TOOLS SECONDS RATE:BATCH:PACE:LOAD...
import os, re, subprocess, sys, threading, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
S = float(sys.argv[2]); DBG = '/sys/kernel/debug/mt7921_sdr/'
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
w = lambda n, v: open(DBG + n, 'w').write(str(v)); w('tx_dry', 'Y'); allc = os.sched_getaffinity(0); os.sched_setaffinity(0, T.quiet_cpus()); X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes()
def cpu():
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                if open(f'/proc/{p}/comm').read().strip() == 'sdr_tx': return p, sum(map(int, open(f'/proc/{p}/stat').read().rsplit(')', 1)[1].split()[11:13])) / 100
            except OSError: pass
    return None, 0
for c in sys.argv[3:]:
    rate, batch, pace, load = (float(x) for x in c.split(':')); rate *= 1e6; w('dplay_batch', int(batch)); w('dplay_pace', int(pace))
    hogs = [subprocess.Popen(['nice', '-n', '19', sys.executable, '-I', '-c', 'while 1: pass'], preexec_fn=lambda c=c: os.sched_setaffinity(0, {c})) for c in allc] if load else []; use = []
    def look(): time.sleep(.5); p, a = cpu(); t = time.time(); time.sleep(S - 1.2); p2, b = cpu(); use.append(100 * (b - a) / (time.time() - t) if p and p == p2 else float('nan'))
    th = threading.Thread(target=look); th.start(); n = int(rate * S) * 4
    try: r = T.stream((X[:min(len(X), n - k)] for k in range(0, n, len(X))), rate)
    except OSError as e: r = None; print(c, e)
    finally: [(h.kill(), h.wait()) for h in hogs]
    th.join()
    if r: print(f'{rate / 1e6:5.2f} MS/s, group {batch:3.0f}, pace {pace:3.0f} %, {"load" if load else "idle"}: cuts {r["cuts"]}, gaps {r["gaps"]}, ring low {r["ring_low"]:5d}, late {r["late"]}, end {r["end"]}, errno {r["errno"]}, feeder CPU {use[0]:.0f} %', flush=True)
w('dplay_batch', 60); w('dplay_pace', 150); w('tx_dry', 'N')
