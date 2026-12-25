# Waterfalls of recorded bursts for the eye: python3 -I waterfall.py REPO OUT.png   (old loop: busair-1, new loop: busair-3; receiver on bus 2, 5790-5810 MHz)
import os, sys
A = sys.argv; os.environ['SET'] = '2'; sys.argv = ['air.py', 'none', A[1]]; exec(open(A[0].rsplit('/', 1)[0] + '/air.py').read().rsplit('\ndict(send=', 1)[0])
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
H = os.path.expanduser('~/.cache/mt-tx/'); P = [('busair-1', 1, '5 MS/s, old loop'), ('busair-3', 1, '5 MS/s, new loop'), ('busair-1', 3, '7.5 MS/s, old loop'), ('busair-3', 4, '7.5 MS/s, new loop'), ('busair-3', 5, '7.5 MS/s, new loop, signal 3.1 MHz wide')]
N = 1024; w = np.hanning(N); fig, ax = plt.subplots(1, 5, figsize=(17, 7), sharey=True)
for a, (d, k, name) in zip(ax, P):
    r = Rec(H + d, '2'); x = json.load(open(H + d + '/runs.json'))[k]; i, j = r.span(x['t0'], x['t1']); q, _ = r.power(i, j, 4); on = i + 4 * np.flatnonzero(q > -45); m0 = on[0] + int(1.0 * FS / NB); n = int(.0022 * FS / 256)
    y = r.z(m0, m0 + n * 256 // NB + 2); y = y - y.mean(); s = np.stack([y[256 * h:256 * h + N] for h in range(n)]); p = np.fft.fftshift(np.abs(np.fft.fft(s * w, axis=1)) ** 2, axes=1); p = np.stack([p[4 * h:4 * h + 4].mean(0) for h in range(n // 4)]); f = np.linspace(-15, 5, N)
    im = a.imshow(db(p / p[:, np.abs(f) < 1].mean()), aspect='auto', extent=[-15, 5, 2.2, 0], vmin=-55, vmax=3, cmap='viridis'); a.set_title(name, fontsize=10); a.set_xlabel('MHz from the carrier')
ax[0].set_ylabel('time, ms'); fig.colorbar(im, ax=ax, label='dB to the band', fraction=.02, pad=.01); fig.savefig(A[2], dpi=85, bbox_inches='tight')
