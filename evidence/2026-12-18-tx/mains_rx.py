# mt-wifi-sdr evidence (FINDINGS "TX"): receive only: does the receivers' noise switch with the mains?   mains_rx.py DIR/PREFIX...
import json, sys
import numpy as np
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
for pre in sys.argv[1:]:
    m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
    ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); t = ix['t'][:nk]; fr = np.fft.fftfreq(nb, 1 / fs); u = (np.abs(fr) > 5e5) & (np.abs(fr) < 8e6); win = np.blackman(nb)
    v = []
    for k in range(nk):
        z = s12(w[k * nb:(k + 1) * nb]) + 1j * s12(w[k * nb:(k + 1) * nb] >> 12); v.append(10 * np.log10(np.median(np.abs(np.fft.fft((z - z.mean()) * win)[u]) ** 2)))
    v = np.array(v); d = v - v.mean(); f = np.arange(10, 400, 0.25); tt = t - t[0]                 # bus 1 has gaps: direct sums at each frequency
    S = np.abs(np.array([np.mean(d * np.exp(-2j * np.pi * x * tt)) for x in f])) * 2; j = int(np.argmax(S))
    print(f'{pre.split("/")[-1]:12s} {m["centre_hz"]/1e6:.0f} MHz, {nk} banks over {t[-1]-t[0]:.1f} s: noise 10/90 % {np.ptp(np.percentile(v, [10, 90])):.1f} dB apart; strongest rhythm {f[j]:.2f} Hz ({S[j]:.1f} dB); at 50 Hz {S[np.argmin(np.abs(f-50))]:.1f} dB, at 100 Hz {S[np.argmin(np.abs(f-100))]:.1f} dB')
