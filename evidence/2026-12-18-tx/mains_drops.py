# mt-wifi-sdr evidence (FINDINGS "TX"): do the transmitter's drops follow the 50 Hz mains noise?   mains_drops.py OUTDIR [tail]
# 0.4 ms blocks: carrier level and the noise beside it. The mains phase comes from the noise in the gaps nearest to each drop.
import json, sys
import numpy as np
from scipy.fft import fft
out = sys.argv[1]; pre = out + '/bus8'; nb, fs = 8192, 20e6
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb)
q = ix['seq'][:nk].astype(np.int64); T = (q - q[0]) * nb / fs; off0 = np.median(ix['t'][:nk] - T); fr = np.fft.fftfreq(nb, 1 / fs); a = np.abs(fr - 5e6) < 1.5e6; b = (np.abs(fr) > 5e5) & (fr < 2.5e6) & (fr > -8e6); win = np.blackman(nb).astype(np.float32)
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int32) - 4096, (x & 0xfff).astype(np.int32)).astype(np.float32); L = np.empty(nk); N = np.empty(nk)
for i in range(0, nk, 256):
    x = np.asarray(w[i * nb:min(nk, i + 256) * nb]).reshape(-1, nb); z = s12(x) + 1j * s12(x >> 12); S = np.abs(fft((z - z.mean(1, keepdims=True)) * win, axis=1, workers=4)) ** 2; L[i:i + len(x)] = 10 * np.log10(S[:, a].sum(1)); N[i:i + len(x)] = 10 * np.log10(np.median(S[:, b], axis=1))
on = L > 84; dead = ~on; e = np.flatnonzero(np.diff(dead.astype(int))) + 1; ed = np.r_[0, e, nk]; runs = [(p, r, bool(dead[p])) for p, r in zip(ed[:-1], ed[1:])]
gaps = [(p, r) for p, r, d in runs if d and r - p > 120]                       # carrier off for more than 50 ms: noise visible
print(f'{out.split("/")[-1]}: {nk * nb / fs:.1f} s, carrier on {on.sum() * nb / fs:.1f} s; gaps usable for the mains phase: {len(gaps)}; noise in gaps 10/90 %: {np.round(np.percentile(N[dead], [10, 90]), 1)} dB')
P = []
for p, r in gaps:
    v = N[p + 2:r - 2]; t = T[p + 2:r - 2]; c = np.mean((v - v.mean()) * np.exp(-2j * np.pi * 50 * t)); P.append((t.mean(), np.angle(c), 2 * abs(c), v.std()))
P = np.array(P); ok = P[:, 2] > 1; print('50 Hz part of the noise per gap (dB):', np.round(P[:, 2], 1).tolist()[:20]); P = P[ok]
ph = np.unwrap(P[:, 1]) if len(P) else []
drops = [p for (p, r, d), (pp, rr, dd) in zip(runs[1:], runs[:-1]) if d and not dd and rr - pp > 5]
ends = []
try:
    J = json.load(open(out + '/bursts.json')); ends = [c['t1'] - off0 for c in J]
except OSError:
    import re
    ends = [float(x) - off0 for x in re.findall(r'^([\d.]+) restored', open(out + '/log.txt').read(), re.M)]
res = []
for p in drops:
    t = T[p]; near = min([abs(t - x) for x in ends], default=9)
    if near < 0.02: continue                                                    # the normal end of a burst
    f = np.interp(t, P[:, 0], ph) if len(P) else np.nan; cyc = ((2 * np.pi * 50 * t + f) / (2 * np.pi)) % 1; res.append(cyc); print(f'  drop at {t:8.4f} s: {cyc * 20:5.1f} ms into the mains cycle (0 = noise at its peak), next gap {min(abs(P[:, 0] - t)) if len(P) else 0:.2f} s away')
if len(res) > 1: r = abs(np.mean(np.exp(2j * np.pi * np.array(res)))); print(f'{len(res)} drops, phase concentration {r:.2f} (1: always the same place; chance of this by luck: {np.exp(-len(res) * r * r):.3f})')
if sys.argv[-1] == 'tail':                                                         # what happened in the last, failed burst
    k = nk - int(1.5 * fs / nb); s = on[k:]; e = np.flatnonzero(np.diff(s.astype(int))) + 1; ed = np.r_[0, e, len(s)]; print('last 1.5 s: ' + '; '.join(f'{T[k + p]:.4f} {"ON" if s[p] else "off"} {(r - p) * nb / fs * 1e3:.1f} ms' for p, r in zip(ed[:-1], ed[1:])))
