# What air.py's data bursts put beside their own band. Samples are held, so the signal repeats at every multiple of the sample rate.
#   python3 -I bleed.py REPO OUTDIR BUS [PNG]      OUTDIR/rxBUS.*: 20 MS/s at 5800 MHz, so -14 to +4 MHz around the carrier can be seen
import importlib.util, json, sys
import numpy as np
A = sys.argv; REPO, OUT, BUS = A[1:4]; sys.argv = [A[0], 'none', REPO]
src = open(__file__.replace('bleed.py', 'air.py')).read().rsplit('dict(send=send', 1)[0]; M = {'__file__': __file__, '__name__': 'air'}; exec(compile(src, 'air.py', 'exec'), M); Rec, NB, FS = M['Rec'], M['NB'], M['FS']
N = 4096; w = np.hanning(N); f = np.fft.fftshift(np.fft.fftfreq(N, 1 / FS)); db = lambda p: 10 * np.log10(np.maximum(p, 1e-30))
def psd(r, i, j, n=1200):
    z = np.stack([r.z(k, k + 1) for k in np.linspace(i, j - 1, min(n, j - i)).astype(int)]).reshape(-1, N); z = z - z.mean()
    return np.fft.fftshift((np.abs(np.fft.fft(z * w, axis=1)) ** 2).mean(0)) / (w ** 2).sum() / FS / 2048 ** 2      # power per Hz, full scale 1
r = Rec(OUT, BUS); C = []; df = FS / N
for x in json.load(open(OUT + '/runs.json')):
    if x['name'] == 'calibration': continue
    i, j = r.span(x['t0'], min(x['t1'], x['t0'] + 3)); q = r.span(x['t0'] - .5, x['t0'] - .1); a, _ = r.power(i, j, 2); fl = np.median(r.power(*q, 4)[0]); on = np.flatnonzero(a > fl + 10) * 2; i0, i1 = i + on[0], i + on[-1]
    P = psd(r, i0 + int(.6 * FS / NB), i1 - int(.05 * FS / NB)); F0 = psd(r, *q); rate = 32768e6 / round(32768e6 / x['rate']); B = M['base'](x['rate']) / 2 * 1.25; c = 5e6 + 25e3; o = f - c
    band = lambda lo, hi: (o >= lo) & (o < hi) & (f > -9.3e6) & (f < 9.3e6)
    S = ((P - F0)[band(-B / 2, B / 2)]).sum() * df; lev = S / B
    print(f"{x['name']}: band {B / 1e6:.2f} MHz wide, {db(S):.1f} dBFS; receiver's floor {db(F0[band(-B / 2, B / 2)].mean() / lev):.1f} dB to it")
    for k in (-1, -2):
        m = band(k * rate - B / 2, k * rate + B / 2); full = m.sum() * df / B
        if full < .3: continue
        g = np.arange(-B / 2, B / 2, 1e4); H = np.sinc((k * rate + g) / rate) ** 2 / np.mean(np.sinc(g / rate) ** 2); s = o[m] - k * rate
        th = db(np.mean(H[np.searchsorted(g, np.clip(s, g[0], g[-1] - 1))]) * full)
        print(f'   copy {k:+d} at {k * rate / 1e6:+.1f} MHz ({100 * full:.0f} % of it seen): {db(((P - F0)[m]).sum() * df / S):.1f} dB to the signal, its peak {db((P - F0)[m].max() / lev):.1f} dBr at {o[m][(P - F0)[m].argmax()] / 1e6:+.2f} MHz; plain hold, no filter: {th:.1f}')
    m = band(-B / 2 - 1.2e6, -B / 2 - .2e6); print(f'   shoulder 0.2-1.2 MHz below the band: {db((P - F0)[m].mean() / lev):.1f} dBr; between band and copy, lowest {db(np.convolve(P, np.ones(41) / 41, "same")[band(-rate + B / 2, -B / 2)].min() / lev):.1f} dBr')
    out = band(-14e6, -B / 2); print(f'   everything seen below the band: {db(((P - F0)[out]).sum() * df / S):.1f} dB to the signal'); C.append((x['name'], o / 1e6, db(P / lev), db(F0 / lev), rate, B))
np.savez_compressed(f'{OUT}/bleed{BUS}.npz', f=C[0][1], **{f'p{k}': c[2] for k, c in enumerate(C)}, **{f'n{k}': c[3] for k, c in enumerate(C)})
if len(A) > 4:
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(len(C), 1, figsize=(10, 2.2 * len(C) + .4), sharex=True, sharey=True); sm = lambda p: db(np.convolve(10 ** (p / 10), np.ones(9) / 9, 'same'))
    for a, (n, o, p, fl, rate, B) in zip(ax, C):
        v = (o > -14.3) & (o < 4.3); a.plot(o[v], sm(p)[v], lw=1.2, color='#2f6fb0', label='signal'); a.plot(o[v], sm(fl)[v], lw=1, color='#999999', label='before the burst'); a.axvspan(-B / 2e6, min(4.3, B / 2e6), color='#2f6fb0', alpha=.08)
        for k in (-1, -2):
            if k * rate / 1e6 > -14.3: a.axvline(k * rate / 1e6, color='#c0504d', ls=':', lw=1.2); a.text(k * rate / 1e6 + .1, 3, f'copy {k:+d}', color='#c0504d', fontsize=8)
        a.set_title(n, loc='left', fontsize=10); a.set_ylabel('dB to the band'); a.grid(alpha=.25)
    ax[0].legend(loc='lower left', fontsize=8); ax[-1].set_xlabel('MHz from the carrier (5805 MHz)'); ax[0].set_ylim(-65, 8); fig.tight_layout(); fig.savefig(A[4], dpi=110)
