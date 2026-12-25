# Waterfalls of recorded sessions, for the eye. Needs matplotlib.   (receiver at 5800 MHz, 20 MS/s: -15 to +5 MHz around the carrier)
#   python3 -I waterfall.py REPO session OUTDIR BUS OUT.png TITLE [FIRST:LAST]        the whole session, bursts named
#   python3 -I waterfall.py REPO errors OUT.png TITLE ERRORS.npz:NAME...               the error of single bursts, chunk by chunk (where.py writes ERRORS.npz)
#   python3 -I waterfall.py REPO zoom OUT.png MS COLUMNS TITLE OUTDIR:BUS:RUN:NAME... a few ms of single bursts next to each other
import json, sys; import numpy as np
sys.path.insert(0, sys.argv[1] + '/tools'); import tx_null as N
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; from matplotlib.colors import LinearSegmentedColormap
BG, INK, DIM = '#191919', '#efefef', '#9c9c9c'; CM = LinearSegmentedColormap.from_list('b', ['#0d0d0d', '#0d366b', '#1c5cab', '#3987e5', '#86b6ef', '#cde2fb', '#ffffff'])
plt.rcParams.update({'figure.facecolor': BG, 'axes.facecolor': BG, 'savefig.facecolor': BG, 'text.color': INK, 'axes.labelcolor': DIM, 'xtick.color': DIM, 'ytick.color': DIM, 'axes.edgecolor': '#383838', 'font.size': 11})
def spec(z, n):
    """rows of n samples -> dBFS, -15 to +5 MHz; the receiver's own constant taken off"""
    w = np.hanning(n); return N.db(np.fft.fftshift(abs(np.fft.fft((z - z.mean()) * w, axis=-1)) ** 2, axes=-1) / w.sum() ** 2)
def start(r, x):
    i, j = np.searchsorted(r.t, [x['t0'], x['t1']]); a = N.level(r, i, j, 4); return i + 4 * np.flatnonzero(a > np.median(a[:4]) + 12)[0]
def session(d, bus, out, title, part='0:99'):
    r = N.Recording(f'{d}/rx{bus}'); X = json.load(open(d + '/runs.json'))[slice(*map(int, part.split(':')))]; t0, t1 = X[0]['t0'] - .5, X[-1]['t1'] + .5; T = np.arange(t0, t1, .015); P = []
    for t in T: k = min(int(np.searchsorted(r.t, t)), r.n - 1); s = spec(r.z(k, k + 1).reshape(-1, 512), 512); P.append(N.db((10 ** (s / 10)).mean(0)))
    P = np.array(P); h = max(5, .62 * len(X) + 1.5); fig, a = plt.subplots(figsize=(11, h), layout='constrained'); im = a.imshow(P, aspect='auto', extent=[-15, 5, t1 - t0, 0], vmin=-85, vmax=-25, cmap=CM, interpolation='nearest')
    for x in X: a.text(5.25, (x['t0'] + x['t1']) / 2 - t0, x['name'], va='center', fontsize=11)
    a.set_xlabel('MHz from the carrier (5805 MHz)'); a.set_ylabel('seconds'); a.set_title(title, loc='left', fontsize=13); fig.colorbar(im, ax=a, location='bottom', label='received level, dBFS in 39 kHz', fraction=.035, aspect=45, pad=.02); fig.savefig(out, dpi=110)
def zoom(out, ms, cols, title, *items):
    cols = int(cols); ms = float(ms); rows = -(-len(items) // cols); fig, ax = plt.subplots(rows, cols, figsize=(4.3 * cols + .8, 4.4 * rows + 1), sharex=True, sharey=True, squeeze=False, layout='constrained'); n = 256; hop = 128 if ms < 2 else 256
    for a, it in zip(ax.flat, items):
        d, bus, k, name = it.split(':', 3); r = N.Recording(f'{d}/rx{bus}'); x = json.load(open(d + '/runs.json'))[int(k)]; b = start(r, x) + int(1.0 * N.FS / N.NB); m = int(ms * 1e-3 * N.FS / hop); z = r.z(b, b + (m * hop + n) // N.NB + 1).ravel()
        s = spec(np.stack([z[hop * q:hop * q + n] for q in range(m)]), n); f = np.linspace(-15, 5, n, endpoint=False); ref = N.db((10 ** (s[:, abs(f) < .6] / 10)).mean())
        im = a.imshow(s - ref, aspect='auto', extent=[-15, 5, ms, 0], vmin=-55, vmax=5, cmap=CM, interpolation='nearest'); a.set_title(name, loc='left', fontsize=11)
    for a in ax[-1]: a.set_xlabel('MHz from the carrier'); a.set_xticks([-10, -5, 0, 5])
    for a in ax[:, 0]: a.set_ylabel('milliseconds')
    for a in ax.flat[len(items):]: a.axis('off')
    fig.suptitle(title, x=.01, ha='left', fontsize=13); fig.colorbar(im, ax=ax, label='dB to the middle of the signal', fraction=.025, aspect=35, pad=.01); fig.savefig(out, dpi=110)
def errors(out, title, *items):
    """each row a chunk of 2048 samples as the PC sends it, one after the other; the worst symbol error in 8 samples"""
    fig, ax = plt.subplots(1, len(items), figsize=(4.3 * len(items) + .8, 5.6), sharex=True, sharey=True, squeeze=False, layout='constrained'); rows = 180
    for a, it in zip(ax.flat, items):
        f, name = it.split(':', 1); z = np.load(f); p = z['p']; k = (p // 2048).astype(int); k -= k.min() + 1; m = (k >= 0) & (k < rows); g = np.zeros((rows, 256)); np.maximum.at(g, (k[m], (p[m] % 2048 // 8).astype(int)), z['e'][m]); g[g == 0] = np.nan
        im = a.imshow(N.db(g), aspect='auto', extent=[0, 2048, rows, 0], vmin=-35, vmax=-3, cmap=CM, interpolation='nearest'); a.set_title(name, loc='left', fontsize=11); a.set_xlabel('sample within the chunk'); a.set_xticks([0, 512, 1024, 1536])
    ax[0, 0].set_ylabel('chunk (0.27 ms each)'); fig.suptitle(title, x=.01, ha='left', fontsize=13); fig.colorbar(im, ax=ax, label='symbol error, dB to the signal', fraction=.025, aspect=35, pad=.01); fig.savefig(out, dpi=110)
if __name__ == '__main__': dict(session=session, zoom=zoom, errors=errors)[sys.argv[2]](*sys.argv[3:])
