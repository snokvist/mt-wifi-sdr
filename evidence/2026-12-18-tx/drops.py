# mt-wifi-sdr evidence (FINDINGS "TX"): when the carrier goes off and comes back within the bursts of an air_sweep.py recording, against the
# program's re-arm grid (every 65536 samples).   drops.py OUTDIR [BURST...]
# env SAVE=PREFIX: the gaps' start times and lengths (s) as PREFIX-BURST.json
# The level is taken every 12.8 us. The grid's phase comes from the re-arms themselves: the ~20 us dips while the carrier is on.
import json, os, sys
import numpy as np
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; S = 256
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r')
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int32) - 4096, (x & 0xfff).astype(np.int32))
for i in map(int, sys.argv[2:] or range(len(B))):
    c = B[i]; t0 = c['t1'] - c['us'] / 1e6; a, b = np.searchsorted(ix['t'], [t0 - 0.03, c['t1'] + 0.03]); L = []
    for k in range(a, b, 64):
        x = np.asarray(w[k * nb:min(b, k + 64) * nb]); L.append((s12(x).astype(np.float32) ** 2 + s12(x >> 12).astype(np.float32) ** 2).reshape(-1, S).mean(1))
    L = 10 * np.log10(np.concatenate(L) + 1e-3); dt = S / fs; on = np.median(L[L > np.percentile(L, 95) - 6]); g = L > on - 8
    e = np.flatnonzero(np.diff(g.astype(int))); P = 65536 / (128e6 * 256 / round(128e6 * 256 / c['rate']))
    start, stop = (e[0] + 1, e[-1] + 1) if len(e) else (0, 0); off = [(x + 1, y + 1) for x, y in zip(e[1:-1:2], e[2:-1:2])]      # off spells inside the burst
    dips = np.array([x for x, y in off if y - x <= 6]) * dt; long = [(x * dt, (y - x) * dt) for x, y in off if y - x > 6]
    if not len(dips): print(f"{i} {c['name']}: no dips seen"); continue
    h = np.exp(2j * np.pi * dips / P).mean(); ph = np.angle(h) / 2 / np.pi * P; rel = lambda t: (t - ph + P / 2) % P - P / 2
    print(f"{i} {c['name']}: on air {(stop - start) * dt:.3f} of {c['us'] / 1e6:.3f} s; {len(dips)} short dips, on one {P * 1e3:.3f} ms grid: {abs(h) * 100:.0f} %; {len(long)} longer gaps, {sum(d for _, d in long) * 1e3:.0f} ms in all")
    if long and 'SAVE' in os.environ: json.dump([(t0 - 0.03 + t, d) for t, d in long], open(f"{os.environ['SAVE']}-{i}.json", 'w'))
    if long:
        s = np.array([rel(t) for t, _ in long]) * 1e3; r = np.array([rel(t + d) for t, d in long]) * 1e3; d = np.array([d for _, d in long]) / P
        print('   gap starts, ms from the nearest re-arm:', ' '.join(f'{x:+.2f}' for x in s[:40])); print('   gap ends:  ', ' '.join(f'{x:+.2f}' for x in r[:40])); print('   lengths in re-arm periods:', ' '.join(f'{x:.2f}' for x in d[:40]))
