# mt-wifi-sdr evidence (FINDINGS "Transmit stream"): how often a stream is cut off with the sender, and so the feeder, on any CPU and on
# quiet_cpus(), in turns, while both 8812BUs record.   sudo python3 -I cores.py RXTEST OUTDIR      Transmitter off: refuses with SDR_TX=1
import importlib.util, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); RXT, OUT = sys.argv[1:3]
sp = importlib.util.spec_from_file_location('t', HERE + '/../../tools/sdr_tx.py'); T = importlib.util.module_from_spec(sp); sp.loader.exec_module(T)
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR_TX=1')
open('/sys/kernel/debug/mt7921_sdr/tx_dry', 'w').write('Y'); every = os.sched_getaffinity(0); N, SECS = 8, 5
P = [subprocess.Popen([RXT, '--pid', '0xb812', '--bus', b, '--port', '1', *x, '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', str(2 * N * SECS + 25),
                       '--rec', f'{OUT}/c{b}', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for b, x in (('1', ['--gapped']), ('8', []))]
time.sleep(6); tot = {}; block = bytes(4 * 65536)
try:
    for k in range(2 * N):
        os.sched_setaffinity(0, every); q = T.quiet_cpus(); name = ('any CPU', 'quiet_cpus()')[k % 2]
        if k % 2: os.sched_setaffinity(0, q)
        if any(p.poll() is not None for p in P): sys.exit('a receiver stopped')
        r = T.stream((block for _ in range(int(SECS * 5e6 / 65536))), 5e6); t = tot.setdefault(name, []); t.append(r)
        print(f"{time.strftime('%T')} {name:12s} {sorted(q) if k % 2 else '':}", r, flush=True)
finally:
    for p in P: p.terminate()
    for p in P: p.wait()
    open('/sys/kernel/debug/mt7921_sdr/tx_dry', 'w').write('N')
for n, t in tot.items(): print(f"{n}: {sum(r['cuts'] > 0 for r in t)} of {len(t)} streams of {SECS} s cut off, {sum(r['cuts'] for r in t)} cuts, ring low {min(r['ring_low'] for r in t)}")
