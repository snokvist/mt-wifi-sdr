# Where in time is the error of a burst of air.py?   python3 -I where.py ../2026-12-25-bus-clock REPO OUTDIR BUS RUN [ERRORS.npz, for waterfall.py errors]
import json, sys; import numpy as np
A = sys.argv; HERE = A[1]; sys.argv = ['air.py', 'none', A[2]]; __file__ = HERE + '/budget.py'
exec(open(HERE + '/budget.py').read().split('def frames(')[0].split("import importlib.util, json, sys\nimport numpy as np\n")[0]); src = open(HERE + '/air.py').read().rsplit('\ndict(send=', 1)[0]; exec(src)
r = Rec(A[3], A[4]); x = json.load(open(A[3] + '/runs.json'))[int(A[5])]; rate = x['rate']; i, j = r.span(x['t0'], x['t1']); a, _ = r.power(i, j, 2); on = np.flatnonzero(a > -50) * 2; i0 = i + on[0] + int(.56 * FS / NB); j = min(i + on[-1] - int(.03 * FS / NB), i0 + int(.8 * FS / NB))
F = {}; f = 5e6; st = int(.2 * FS / NB); ov = 2.3 * 2 * B.N / base(rate)
for k in range(i0, j - int(ov * FS / NB), st): y = r.z(k, min(j, k + st + int(np.ceil(ov * FS / NB)))); G, _, f = B.rx(y - y.mean(), FS, 5e6, rate); F.update({q['n']: q for q in G})
n = np.array(sorted(F)); E = np.stack([abs(F[k]['err']) ** 2 for k in n]); sps = 2 * sent(rate) / base(rate); pos = int(.5 * sent(rate)) + n[:, None] * sps * B.N + sps * np.arange(B.N); D = np.zeros(E.shape[1], bool); D[B.DATA] = True
e = E[:, D].ravel(); p = pos[:, D].ravel(); len(A) > 6 and np.savez(A[6], e=e, p=p); m = e.mean(); med = np.median(e)
print(f"{x['name']}: {len(n)} frames, mean error {10 * np.log10(m):.1f} dB, by the median {10 * np.log10(med / np.log(2)):.1f} dB; share of the error in the worst 0.1 / 1 / 5 % of symbols:", *[f'{100 * np.sort(e)[-int(len(e) * q):].sum() / e.sum():.0f} %' for q in (.001, .01, .05)])
w = int(8192 // sps); s = (e - m)
for T in (8, 64, 128, 240, 256, 480, 512, 1024, 2048, 4096, 8192, 24576):
    b = (p % T / T * min(64, T / sps)).astype(int); c = np.bincount(b); v = np.bincount(b, e) / np.maximum(c, 1); v = v[c > 0]; cc = c[c > 0]; exp = e.std() / np.sqrt(cc.mean()); print(f'  fold {T}: spread {v.std() / m:.3f} of the mean (chance {exp / m:.3f}), max {v.max() / m:.2f}')
b = (p % 2048 // 32).astype(int); v = np.bincount(b, e) / np.bincount(b) / m; print('  over a chunk of 2048, by 32 samples:', ' '.join(f'{q:.1f}' for q in v))
big = np.flatnonzero(e > 12 * m); g = np.diff(p[big]); g = g[g > 40]; print('  big errors', len(big), '; distance between groups of them, samples:', np.percentile(g, [5, 25, 50, 75, 95]).round() if len(g) else '-')
