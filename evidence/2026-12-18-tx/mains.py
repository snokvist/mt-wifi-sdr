# mt-wifi-sdr evidence (FINDINGS "TX"): is the 50 Hz amplitude switching a reflection, the transmitter or the receiver?  mains.py OUTDIR
# Per bank: complex level of the tone (+1 MHz) and of its sampling image (f - rate, -12 dB), then the two states of the switching.
import json, sys
import numpy as np
out = sys.argv[1]; s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
B = json.load(open(out + '/bursts.json')); c = [x for x in B if x['kind'] == 'tone'][0]
for bus in ('bus8', 'bus1'):
    m = json.load(open(f'{out}/{bus}.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
    ix = np.fromfile(f'{out}/{bus}.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.memmap(f'{out}/{bus}.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); t = ix['t'][:nk]; n = np.arange(nb) / fs
    def bank(k): z = s12(w[k * nb:(k + 1) * nb]) + 1j * s12(w[k * nb:(k + 1) * nb] >> 12); return z
    sel = np.flatnonzero((t > c['t1'] - c['us'] / 1e6 + 0.05) & (t < c['t1'] - 0.05)); rate = 128e6 * 256 / round(128e6 * 256 / c['rate'])
    z0 = bank(sel[0]); F = np.abs(np.fft.fft(z0 * np.hanning(nb), 16 * nb)); fr = np.fft.fftfreq(16 * nb, 1 / fs); g = np.abs(fr - rx - c['ftone']) < 80e3; f = fr[g][np.argmax(F[g])]
    win = np.hanning(nb); win /= win.sum(); P, I, R = [], [], []
    for k in sel:
        z = bank(k) * win; P.append(np.sum(z * np.exp(-2j * np.pi * f * n))); I.append(np.sum(z * np.exp(-2j * np.pi * (f - rate) * n)))
    P, I = np.array(P), np.array(I); a = np.abs(P) / np.abs(P).mean(); thr = (np.percentile(a, 10) + np.percentile(a, 90)) / 2; hi = a > thr
    print(f'{bus}: tone high/low state: {np.median(np.abs(P[hi]))/np.median(np.abs(P[~hi])):.3f} (high {hi.mean()*100:.0f} % of the time); image at {(c["ftone"]-rate)/1e6:+.2f} MHz: {np.median(np.abs(I[hi]))/np.median(np.abs(I[~hi])):.3f}')
    if np.all(np.diff(ix['seq'][sel].astype(np.int64)) == 1):               # contiguous: phase steps at the switching instants
        ph = np.unwrap(np.angle(P * np.exp(-2j * np.pi * f * nb / fs * np.arange(len(P))))); e = np.flatnonzero(np.diff(hi.astype(int)))
        e = e[(e > 12) & (e < len(ph) - 13)]; up, dn = [], []
        for j in e:
            x = np.arange(-10, 12); ok = (x < -1) | (x > 2)                   # phase just after minus just before, common slope removed
            if np.any(hi[j - 10:j] != hi[j]) or np.any(hi[j + 2:j + 12] != hi[j + 1]): continue
            M = np.stack([np.ones(ok.sum()), x[ok], (x[ok] > 0)], 1); (up if hi[j + 1] else dn).append(np.linalg.lstsq(M, ph[j + x[ok]], rcond=None)[0][2])
        if up and dn: print(f'   phase step going high {np.degrees(np.median(up)):+.1f} deg (spread {np.degrees(np.std(up)):.1f}, {len(up)} steps), going low {np.degrees(np.median(dn)):+.1f} deg ({len(dn)} steps)')
    T = np.array([t[sel[j]] for j in range(len(sel))]); rel = np.angle(I / P ** 1)
    # receiver gain: noise power before the first burst, folded at 20 ms
    q = np.flatnonzero((t > B[0]['t1'] - B[0]['us'] / 1e6 - 2.2) & (t < B[0]['t1'] - B[0]['us'] / 1e6 - 0.35)); pw = np.array([np.median(np.abs(np.fft.fft((lambda z: z - z.mean())(bank(k)) * win)[(np.abs(fr[::16]) > 5e5) & (np.abs(fr[::16]) < 8e6)]) ** 2) for k in q]); pw /= np.median(pw)
    h = ((t[q] % 0.02) * 500).astype(int); h2 = ((t[sel] % 0.02) * 500).astype(int)
    print(f'   folded at 20 ms, 2 ms steps: noise amplitude (% from mean) ' + ' '.join(f'{(np.sqrt(np.median(pw[h == i]))-1)*100:+.1f}' for i in range(10)) + '\n                               tone amplitude             ' + ' '.join(f'{(np.median(a[h2 == i])-1)*100:+.1f}' for i in range(10)))
