# mt-wifi-sdr evidence (FINDINGS "TX"): amplitude and phase of a played tone against time, and folded at the message period.
#   tone_time.py PREFIX T0 F_OFFSET_KHZ [FOLD_US]    T0 unix time inside the burst; recording of wsdr_rxtest
import json, sys
import numpy as np
pre, t0, foff = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]); fold = float(sys.argv[4]) if len(sys.argv) > 4 else 10.24
m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(idx), len(w) // nb)
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
N = 10; k = int(np.searchsorted(idx['t'][:nk], t0))
while np.any(np.diff(idx['seq'][k:k + N].astype(np.int64)) != 1) or np.any(idx['fl'][k:k + N]): k += 1
x = np.asarray(w[k * nb:(k + N) * nb]); z = s12(x) + 1j * s12(x >> 12); z = z - z.mean(); n = len(z)
F = np.fft.fft(z * np.hanning(n)); fr = np.fft.fftfreq(n, 1 / fs); g = 5805e6 + foff * 1e3 - m['centre_hz']
near = np.abs(fr - g) < 40e3; f = fr[near][np.argmax(np.abs(F[near]))]
print(f'{pre.split("/")[-1]}: fs {fs/1e6:g} MS/s, {n/fs*1e3:.2f} ms, strongest line {(f - g)/1e3:+.2f} kHz from the guess')
b = z * np.exp(-2j * np.pi * f * np.arange(n) / fs)
D = int(round(fs * 1e-6)); d = b[:n // D * D].reshape(-1, D).mean(1)          # 1 us = one tone period: images average out
ph = np.unwrap(np.angle(d)) / (2 * np.pi); a = np.abs(d) / np.median(np.abs(d))
print('1 us steps, first 60 us: phase in us of delay (1 cycle = 1 us) / relative amplitude')
for o in range(0, 60, 15): print('  ' + ' '.join(f'{-p:+.2f}/{q:.2f}' for p, q in zip(ph[o:o + 15] - ph[0], a[o:o + 15])))
print('every 20 us, delay in us over 1 ms:', ' '.join(f'{-p:+.2f}' for p in ph[:1000:20] - ph[0]))
dp = -np.diff(ph); t = np.arange(len(dp)) * D / fs * 1e6
bins = ((t % fold) / fold * 16).astype(int)
print(f'folded at {fold} us, mean delay gained per us (ns):', ' '.join(f'{dp[bins == i].mean() * 1e3:+.0f}' for i in range(16)))
print(f'amplitude dips below half: {np.mean(a < 0.5) * 100:.1f} % of 1 us steps; delay step > 100 ns: {np.mean(np.abs(dp) > 0.1) * 100:.1f} %')
