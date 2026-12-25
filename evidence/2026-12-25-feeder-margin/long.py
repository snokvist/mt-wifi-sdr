# TRANSMITTER OFF, the driver as it is: past the 32-bit wrap of the card's report (9.5 min at 7.5 MS/s), packets, the tightest rate. The driver compares the sums at the end.   long.py TOOLS wrap|packets|RATE:SECONDS ...
import os, subprocess, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
D = '/sys/kernel/debug/mt7921_sdr/tx_dry'; open(D, 'w').write('Y'); os.sched_setaffinity(0, T.quiet_cpus()); rng = np.random.default_rng(1); X = rng.integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes()
def cont(rate, s): n = int(rate * s) * 4; return T.stream((X[:min(len(X), n - k)] for k in range(0, n, len(X))), rate)
def packets(rate, s):
    def g():
        t = time.time()
        while time.time() < t + s: yield X[:4 * int(rng.integers(200, 40000))]; time.sleep(float(rng.uniform(.0005, .02)))
    return T.stream(g(), rate)
for a in sys.argv[2:]:
    t0 = time.time(); r = cont(7.5e6, 660) if a == 'wrap' else packets(7.5e6, 60) if a == 'packets' else cont(*(float(v) for v in a.split(':'))); time.sleep(.1)
    bad = subprocess.run(['journalctl', '-k', '--since', f'@{t0:.3f}', '-o', 'cat'], capture_output=True, text=True).stdout.count('did not play'); print(time.strftime('%T'), a, r, 'sum', 'WRONG' if bad else 'right', flush=True)
open(D, 'w').write('N')
