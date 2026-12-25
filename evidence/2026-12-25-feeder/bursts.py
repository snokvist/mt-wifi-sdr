# TRANSMITTER OFF: 8 s bursts at 5.85 MS/s with load on every CPU, the feeder sleeping (60) and the old way (0)
import os, subprocess, sys; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
D = '/sys/kernel/debug/mt7921_sdr/'; open(D + 'tx_dry', 'w').write('Y'); X = np.random.default_rng(1).integers(-9000, 9000, 2 * 23400000, dtype=np.int16).tobytes()
hogs = [subprocess.Popen(['nice', '-n', '19', sys.executable, '-I', '-c', 'while 1: pass'], preexec_fn=lambda c=c: os.sched_setaffinity(0, {c})) for c in range(os.cpu_count())]; os.sched_setaffinity(0, T.quiet_cpus())
try:
    for b in (60, 0, 60, 0): open(D + 'dplay_batch', 'w').write(str(b)); r = T.burst(X, 5.85e6); print('burst 4 s, group', b, r, flush=True)
finally: [(h.kill(), h.wait()) for h in hogs]; open(D + 'dplay_batch', 'w').write('60'); open(D + 'tx_dry', 'w').write('N')
