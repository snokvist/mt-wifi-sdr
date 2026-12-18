# mt-wifi-sdr evidence (FINDINGS "TX"): amplitude of a played tone over a whole burst, on both receivers.   amp_time.py OUTDIR
import json, sys
import numpy as np
out = sys.argv[1]; s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
def load(bus, c, K=8):
    m = json.load(open(f'{out}/{bus}.json')); nb, fs = m['bank_samples'], m['sample_rate']
    ix = np.fromfile(f'{out}/{bus}.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.memmap(f'{out}/{bus}.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); t = ix['t'][:nk]
    sel = np.flatnonzero((t > c['t1'] - c['us'] / 1e6 + 0.05) & (t < c['t1'] - 0.05)); A = []; f = None
    for k in sel:
        z = s12(w[k * nb:(k + 1) * nb]) + 1j * s12(w[k * nb:(k + 1) * nb] >> 12); z = z - z.mean()
        if f is None:
            F = np.abs(np.fft.fft(z * np.hanning(nb), 8 * nb)); fr = np.fft.fftfreq(8 * nb, 1 / fs); g = 5805e6 - m['centre_hz'] + c['ftone']; n = np.abs(fr - g) < 80e3; f = fr[n][np.argmax(F[n])]
        y = z * np.exp(-2j * np.pi * f * np.arange(nb) / fs); A.append(y.reshape(K, -1).mean(1))
    return t[sel], ix['seq'][sel].astype(np.int64), np.array(A), nb / fs
for c in json.load(open(out + '/bursts.json')):
    if c['kind'] != 'tone': continue
    r = {b: load(b, c) for b in ('bus8', 'bus1')}; print(c['name'])
    for b, (t, q, A, T) in r.items():
        a = np.abs(A); a = a / a.mean(); per = a.mean(1)
        print(f'  {b}: {len(t)} banks of {T*1e3:.2f} ms; amplitude rms {a.std()*100:.1f} %, range {a.min():.2f}-{a.max():.2f}; inside a bank {np.mean(a.std(1))*100:.1f} %')
    t, q, A, T = r['bus8']; a = np.abs(A).ravel(); a = a / a.mean() - 1
    if np.all(np.diff(q) == 1):
        dt = T / A.shape[1]; S = np.abs(np.fft.rfft(a * np.hanning(len(a)))) / len(a) * 4; fr = np.fft.rfftfreq(len(a), dt); top = []
        S2 = S.copy()
        for _ in range(8): j = int(np.argmax(S2)); top.append((fr[j], S[j])); S2[max(0, j - 4):j + 5] = 0
        print('  bus8 strongest amplitude lines: ' + ', '.join(f'{x:.1f} Hz {y*100:.1f} %' for x, y in top))
        P = S ** 2; print('  bus8 share of the variation by band: ' + ', '.join(f'{lo}-{hi} Hz {P[(fr >= lo) & (fr < hi)].sum()/P[1:].sum()*100:.0f} %' for lo, hi in ((0.1, 20), (20, 90), (90, 110), (110, 1000), (1000, 10000))))
        print('  bus8, first 80 ms in 2 ms steps (% from mean): ' + ' '.join(f'{v*100:+.0f}' for v in a[:int(0.08 / dt)][:int(2e-3 / dt) * 40].reshape(40, -1).mean(1)))
    else: print('  bus8 has gaps')
    a8 = np.abs(A).mean(1); t1, _, A1, _ = r['bus1']; a1 = np.abs(A1).mean(1)
    # host timestamps: find the offset between the receivers that fits best, +-5 ms
    cc = [(np.corrcoef(np.interp(t1 + o, t, a8), a1)[0, 1], o) for o in np.arange(-5e-3, 5e-3, 1e-4)]
    print(f'  bus1 against bus8: correlation {max(cc)[0]:+.2f} at {max(cc)[1]*1e3:+.1f} ms, most negative {min(cc)[0]:+.2f} at {min(cc)[1]*1e3:+.1f} ms')
    # folded at the 100 Hz mains half cycle
    for b, (tt, _, AA, _) in r.items():
        x = np.abs(AA).mean(1); x = x / x.mean(); h = ((tt % 0.01) * 1000).astype(int); print(f'  {b} folded at 10 ms (% from mean): ' + ' '.join(f'{(x[h == i].mean()-1)*100:+.1f}' for i in range(10)))
