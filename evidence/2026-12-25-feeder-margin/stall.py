# TRANSMITTER OFF, driver with test.patch. How long may the feeder's thread be held up, and how wrong may the clock be?   stall.py TOOLS SECONDS "MS/s us ppm" ...
import os, subprocess, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
D = '/sys/kernel/debug/mt7921_sdr/'; put = lambda n, v: open(D + n, 'w').write(str(v)); get = lambda n: int(open(D + n).read())
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
def wrong(t0): return subprocess.run(['journalctl', '-k', '--since', f'@{t0:.3f}', '-o', 'cat'], capture_output=True, text=True).stdout.count('did not play')
put('tx_dry', 'Y'); os.sched_setaffinity(0, T.quiet_cpus()); X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes(); S = float(sys.argv[2])
for c in sys.argv[3:]:
    rate, us, ppm = c.split(); rate = float(rate) * 1e6; put('dplay_stall', us); put('dplay_skew', ppm); n0 = get('dplay_stalls'); n = int(rate * S) * 4; t0 = time.time()
    r = T.stream((X[:min(len(X), n - k)] for k in range(0, n, len(X))), rate); time.sleep(.05)
    print(f'{rate / 1e6:.2f} MS/s, held up {us:>4s} us {get("dplay_stalls") - n0:3d} times, clock {ppm:>4s} ppm fast: cuts {r["cuts"]:3d}, gaps {r["gaps"]}, late {r["late"]}, ring low {r["ring_low"]}, end {r["end"]}, sum {"WRONG" if wrong(t0) else "right"}', flush=True)
put('dplay_stall', 0); put('dplay_skew', 0); put('tx_dry', 'N')
