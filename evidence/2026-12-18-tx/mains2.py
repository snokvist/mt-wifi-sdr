# mt-wifi-sdr evidence (FINDINGS "TX"): inside the tone burst, bank by bank: does the receiver's noise move with the tone level?
# And the noise's spectrum and timing with the transmitter off.   mains2.py OUTDIR
import json, sys
import numpy as np
out = sys.argv[1]; s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
B = json.load(open(out + '/bursts.json')); c = [x for x in B if x['kind'] == 'tone'][0]; q0 = B[0]['t1'] - B[0]['us'] / 1e6
for bus in ('bus8', 'bus1'):
    m = json.load(open(f'{out}/{bus}.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
    ix = np.fromfile(f'{out}/{bus}.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.memmap(f'{out}/{bus}.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); t = ix['t'][:nk]; win = np.blackman(nb); fr = np.fft.fftfreq(nb, 1 / fs)
    def spec(k): z = s12(w[k * nb:(k + 1) * nb]) + 1j * s12(w[k * nb:(k + 1) * nb] >> 12); return np.abs(np.fft.fft((z - z.mean()) * win)) ** 2 / (win ** 2).sum() / 2048 ** 2 / nb
    sel = np.flatnonzero((t > c['t1'] - c['us'] / 1e6 + 0.05) & (t < c['t1'] - 0.05)); S = np.array([spec(k) for k in sel])
    tone = np.sqrt(S[:, np.abs(fr - rx - 1e6) < 1e5].sum(1)); far = (fr < -2e6) & (fr > -8e6); nz = np.sqrt(np.median(S[:, far], axis=1))
    print(f'{bus}, tone burst: correlation of noise (5792-5798 MHz) and tone level {np.corrcoef(np.log(nz), tone)[0, 1]:+.2f}; noise in low / high tone state: {20*np.log10(np.median(nz[tone < np.median(tone)*0.95])/np.median(nz[tone > np.median(tone)])) if np.any(tone < np.median(tone)*0.95) else float("nan"):+.1f} dB')
    sel = np.flatnonzero((t > q0 - 2.0) & (t < q0 - 0.4)); S = np.array([spec(k) for k in sel]); n = 10 * np.log10(np.median(S[:, far], axis=1)); lo, hi = np.percentile(n, [10, 90]); on = n > (lo + hi) / 2
    print(f'   transmitter off: noise {lo:.1f} / {hi:.1f} dBFS per bin (10 / 90 %), in the high state {on.mean()*100:.0f} % of the time')
    ed = np.arange(-8, 8.1, 2) * 1e6; r = [10 * np.log10(np.median(S[on][:, (fr >= a) & (fr < b)]) / np.median(S[~on][:, (fr >= a) & (fr < b)])) for a, b in zip(ed[:-1], ed[1:])]
    print('   rise of the noise across 5792-5808 MHz, 2 MHz steps (dB): ' + ' '.join(f'{x:.1f}' for x in r) + f'; gain word in the recording: {sorted(set(np.round(ix["g"][sel], 1).tolist()))[:4]}')
    tt = np.arange(t[0], t[nk - 1], 0.5); line = []
    for a in tt[:60]:                                                          # how the switching develops over the recording (tone or not)
        k = np.flatnonzero((t >= a) & (t < a + 0.06)); v = np.array([10 * np.log10(np.median(spec(j)[far])) for j in k]) if len(k) else np.array([np.nan]); line.append(np.ptp(np.percentile(v, [10, 90])) if len(v) > 3 else np.nan)
    print('   noise switching depth every 0.5 s (dB): ' + ' '.join(f'{x:.0f}' for x in line))
