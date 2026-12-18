# mt-wifi-sdr evidence (FINDINGS "TX"): dropouts within the data, with the driver that waits until TX stays on (branch tx-settle).   settle.py OUTDIR
# An air_sweep.py recording of tx= bursts. The data is the last `us` microseconds before the carrier's end. A dropout: off for over 77 us (a re-arm's dip is ~20 us).
# While the driver waits, only the carrier's remainder is sent, ~23 dB below the data: the wait is taken from the call's length instead.
import json, re, sys
import numpy as np
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; S = 256; dt = S / fs
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r')
s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
bad = clean = ta = 0
for i, c in enumerate(B):
    a, b = np.searchsorted(ix['t'], [c['t0'] - 0.02, c['t1'] + 0.03]); L = []
    for k in range(a, b, 64):
        x = np.asarray(w[k * nb:min(b, k + 64) * nb]); L.append((s12(x).astype('f4') ** 2 + s12(x >> 12).astype('f4') ** 2).reshape(-1, S).mean(1))
    L = 10 * np.log10(np.concatenate(L) + 1e-3); on = np.median(L[L > np.percentile(L, 95) - 6]); g = L > on - 8; e = np.flatnonzero(np.diff(np.r_[0, g.astype(np.int8), 0]))
    up, dn = e[::2], e[1::2]; end = dn[-1]; data = end - c['us'] / 1e6 / dt
    off = [(x, y) for x, y in zip(dn[:-1], up[1:]) if y - x > 6]; after = [o for o in off if o[0] >= data - 1]
    r = int(re.search(r'restarts (\d+)', c['log'])[1]); extra = (c['t1'] - c['t0']) * 1e3 - c['us'] / 1e3; bad += r > 0; clean += r > 0 and not after; ta += len(after)
    skip = np.diff(ix['seq'][a:b].astype(np.int64)); ls = int((skip - 1).sum())
    print(f"{i:2d}: on {on:.0f} dB, floor {np.percentile(L, 1):.0f}; restarts {r}; call {extra:.0f} ms longer than the data; dropouts in the data {len(after)} ({sum(y - x for x, y in after) * dt * 1e3:.1f} ms)" + (f'; recorder lost {ls} banks' if ls else '') + ''.join(f' [{(x - data) * dt * 1e3:.1f}+{(y - x) * dt * 1e3:.2f}]' for x, y in after[:12]))
print(f'{len(B)} bursts; {bad} bad starts (restarts > 0), {clean} of them with no dropout in the data; dropouts in the data {ta}')
