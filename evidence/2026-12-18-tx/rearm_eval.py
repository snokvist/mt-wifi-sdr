# mt-wifi-sdr evidence (FINDINGS "TX"): does re-arming the TX path while playing cure its drops, and what does it cost?   rearm_eval.py OUTDIR
import json, re, sys
import numpy as np
from scipy.signal import firwin, oaconvolve
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; nb, fs = 8192, 20e6
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int32) - 4096, (x & 0xfff).astype(np.int32)).astype(np.float32); lp = firwin(101, 1.6e6, fs=fs).astype(np.float32)
R = []
for i, c in enumerate(B):
    k0, k1 = np.searchsorted(T, [c['t1'] - c['us'] / 1e6 + 0.002, c['t1'] - 0.008]); P = []
    k1 = k0 + (k1 - k0) // 5 * 5                                              # 5 blocks are a whole number of 2 us steps
    for a in range(k0, k1, 510):                                              # power per 2 us, 1.6 MHz around 5805
        x = np.asarray(w[a * nb:min(k1, a + 510) * nb]); z = s12(x) + 1j * s12(x >> 12); y = oaconvolve((z - z.mean()) * np.tile(np.array([1, -1j, -1, 1j], np.complex64), len(z) // 4), lp, 'same'); P.append((np.abs(y) ** 2).reshape(-1, 40).mean(1))
    R.append(np.concatenate(P))
top = max(np.median(P) for P in R); silent = {}
for i, (c, P) in enumerate(zip(B, R)):
    m = top; st = re.search(r'TX status (\w+)', c.get('log', '')); st = {'000001f4': 'on', '000001d4': 'OFF'}.get(st[1], st[1]) if st else '?'; again = c['log'].count('full restarts so far') - 1
    on = np.convolve(P, np.ones(25) / 25, 'same') > m / 20; e = np.flatnonzero(np.diff(on.astype(int))) + 1; ed = np.r_[0, e, len(on)]; off = [(p * 2e-6, (q - p) * 2e-3) for p, q in zip(ed[:-1], ed[1:]) if not on[p] and q - p >= 50]        # 0.1 ms or more: FM leaves the 1.6 MHz for moments
    per = 65536 * round(128e6 * 256 / c['rate']) / 256 / 128e6 / 2e-6; n = int(round(per)); ph = (np.arange(len(P)) % per).astype(int); live = np.repeat(True, len(P))
    for p, d in off: live[max(0, int(p / 2e-6) - 100):int((p + d / 1e3) / 2e-6) + 100] = False
    f = np.bincount(ph[live], P[live], n + 1)[:n] / np.maximum(np.bincount(ph[live], minlength=n + 1)[:n], 1) / m; lo = np.flatnonzero(f < np.median(f) * 0.5); j = int(np.argmin(f))
    print(f"{i:2d} {c['name']:24s} {c['us']/1e6:.2f} s, end {c['end']}, before playing {st}{f' ({again} full restarts)' if again > 0 else ''}: {len(off)} drops, off {sum(d for _, d in off):.1f} ms in all {[(round(float(p), 3), round(float(d), 2)) for p, d in off][:10]}; folded over 65536 samples: lowest {f[j] / np.median(f) * 100:.0f} % of the power, below half for {len(lo) * 2} us")
