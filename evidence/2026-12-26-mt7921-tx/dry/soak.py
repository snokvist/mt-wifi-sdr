# TRANSMITTER OFF: a long stream, then packets, then the ends of streams of odd lengths; the driver compares what was played.   soak.py TOOLS SECONDS
import subprocess, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
D = '/sys/kernel/debug/mt7921_sdr/'; open(D + 'tx_dry', 'w').write('Y'); X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes(); t00 = time.time(); R = 35e6 / 6
def go(name, src, want):
    r = T.stream(src, R); ok = r['samples'] == want and r['end'] == 1 and not (r['cuts'] or r['late'] or r['errno']); print(time.strftime('%T'), 'ok  ' if ok else 'FAIL', name, r, '|', open(D + 'dplay_stat').read().strip().replace('\n', '; '), flush=True)
S = float(sys.argv[2]); n = int(R * S) * 4; go(f'{S:.0f} s without a pause', (X[:min(len(X), n - k)] for k in range(0, n, len(X))), n // 4)
def pack(c, m):
    t0 = time.monotonic()
    for k in range(c):
        w = t0 + k * .01 - time.monotonic()
        if w > 0: time.sleep(w)
        yield X[:m * 4]
go('1000 packets of 2533 samples in 10 s', pack(1000, 2533), 2533000)
for m in (1, 1000, 1023, 1025, 4111, 20481, 99999): go(f'{m} samples', [X[:m * 4]], m)
open(D + 'tx_dry', 'w').write('N'); time.sleep(.1); print('played wrong:', subprocess.run(['journalctl', '-k', '--since', f'@{t00:.3f}', '-o', 'cat'], capture_output=True, text=True).stdout.count('did not play'))
