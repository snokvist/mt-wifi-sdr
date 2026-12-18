# mt-wifi-sdr evidence (FINDINGS "TX"): is another signal on the air just before the transmitter switches itself off?
#   trigger.py OUTDIR     (a watch.py recording) 0.1 ms steps, everything in the 20 MHz except the carrier
import json, re, sys
import numpy as np
from scipy.signal import firwin, fftconvolve
out = sys.argv[1]; pre = out + '/bus8'; nb, fs = 8192, 20e6; log = open(out + '/log.txt').read()
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
lp = firwin(801, 4e5, fs=fs)
def steps(k0, n):                                                             # carrier level, and level of the rest, per 0.1 ms
    x = np.asarray(w[k0 * nb:(k0 + n) * nb]); z = s12(x) + 1j * s12(x >> 12); z = z - np.mean(z); t = np.arange(len(z)); y = z * np.exp(-2j * np.pi * 5.0e6 / fs * t); c = fftconvolve(y, lp, 'same'); r = y - c; m = len(z) // 2000 * 2000
    p = lambda v: 10 * np.log10(np.mean(np.abs(v[:m].reshape(-1, 2000)) ** 2, 1) + 1e-9); return p(c), p(r)
ev = [float(x) for x in re.findall(r'^([\d.]+) EVENT \d+: carrier off', log, re.M)]; on = [float(x) for x in re.findall(r'^([\d.]+) status on', log, re.M)]
print('transmitter off (gap): rest', np.round(np.percentile(steps(int(np.searchsorted(T, T[0] + 0.3)), 40)[1], [50, 99]), 1), 'dB (50 / 99 %)')
ctl = np.concatenate([steps(int(np.searchsorted(T, t + 0.2)), 12)[1] for t in on]); print(f'carrier on, {len(ctl) / 1e4:.2f} s from all bursts: rest 50 / 90 / 99 / 99.9 %: {np.round(np.percentile(ctl, [50, 90, 99, 99.9]), 1)} dB')
for i, t in enumerate(ev):
    k = int(np.searchsorted(T, t)) - 40; c, r = steps(k, 50); j = np.flatnonzero((c[1:] < c[:-1] - 15))
    if not len(j): print(f'event {i}: edge not found'); continue
    j = j[0] + 1; print(f'event {i}: rest in the 1.5 ms before the cut, 0.1 ms steps: ' + ' '.join(f'{v:.0f}' for v in r[max(0, j - 15):j]) + ' | after: ' + ' '.join(f'{v:.0f}' for v in r[j:j + 12]) + f'   carrier {c[j-2]:.0f} -> {c[min(j+2, len(c)-1)]:.0f}')
