# mt-wifi-sdr evidence (FINDINGS "TX"): does the carrier go off when the sender is killed in mid burst?  tx_kill.py RXTEST OUTDIR FILE.cs16 RATE
# Level at 5805 +-1.5 MHz on bus 8 in 10 ms steps: before the burst, during it, and after SIGKILL 1 s into it.
import json, os, signal, subprocess, sys, time
import numpy as np
rxt, out, f, rate = sys.argv[1:5]; here = os.path.dirname(os.path.abspath(__file__)); pre = out + '/kill'
rx = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', '30', '--rec', pre, '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for l in rx.stdout:
    if '"streaming"' in l: break
else: sys.exit('receiver not streaming')
time.sleep(0.5); t0 = time.time(); p = subprocess.Popen([sys.executable, '-I', here + '/../../tools/sdr_tx.py', f, rate]); time.sleep(1.2); tk = time.time(); p.send_signal(signal.SIGKILL); p.wait(); tw = time.time(); time.sleep(1.5)
rx.send_signal(signal.SIGINT); rx.communicate(timeout=60)
m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r')
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64)); band = abs(np.fft.fftfreq(nb, 1 / fs) - (5805e6 - m['centre_hz'])) < 1.5e6; n = min(len(ix), len(w) // nb); T = ix['t'][:n]
lev = np.array([10 * np.log10(np.sum(abs(np.fft.fft((lambda z: z - z.mean())(s12(w[k * nb:(k + 1) * nb]) + 1j * s12(w[k * nb:(k + 1) * nb] >> 12)) * np.hanning(nb))[band]) ** 2)) for k in range(0, n, 12)]); t = T[::12][:len(lev)]
q, on, af = np.median(lev[t < t0]), np.median(lev[(t > tk - 0.4) & (t < tk)]), np.median(lev[t > tw + 0.05]); last = t[lev > (q + on) / 2].max()
print(f'before {q:.1f} dB, sending {on:.1f}, after the kill {af:.1f}; carrier last seen {(last - tk) * 1e3:+.0f} ms from SIGKILL, process gone after {(tw - tk) * 1e3:.0f} ms')
os.remove(pre + '.u64'); sys.exit(not (on > q + 15 and abs(af - q) < 4 and last - tk < 0.1))
