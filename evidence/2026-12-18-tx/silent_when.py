# mt-wifi-sdr evidence (FINDINGS "TX"): level at 5805 MHz around the start of chosen bursts, bank by bank (0.41 ms), against
# mt_tone.py's own times.   silent_when.py OUTDIR BURST...
import json, re, sys
import numpy as np
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64)); fr = np.fft.fftfreq(nb, 1 / fs) - rx; win = np.hanning(nb)
def lev(k):
    x = w[k * nb:(k + 1) * nb]; z = s12(x) + 1j * s12(x >> 12); S = np.abs(np.fft.fft((z - z.mean()) * win)) ** 2
    return 10 * np.log10(S[np.abs(fr) < 1.5e6].sum()), 10 * np.log10(S[np.abs(fr) < 1e5].sum())        # the signal, and near the carrier
for i in map(int, sys.argv[2:]):
    c = B[i]; t0 = c['t1'] - c['us'] / 1e6; ev = re.findall(r'^([\d.]{14,}) (tone on|play start|play x|restored)', c.get('log', ''), re.M)
    print(f"=== {out.split('/')[-1]} burst {i} {c['name']}; times from the program's start: " + ', '.join(f'{n} {(float(t)-t0)*1e3:+.1f} ms' for t, n in ev))
    ks = np.arange(*np.searchsorted(T, [t0 - 0.25, t0 + 0.06])); L = np.array([lev(k) for k in ks]); tt = (T[ks] - t0) * 1e3; st = np.digitize(L[:, 0], [78, 105]); ed = np.r_[0, np.flatnonzero(np.diff(st)) + 1, len(st)]
    for a, b in zip(ed[:-1], ed[1:]):
        if b - a >= 2 or st[a] != 0: print(f'   {tt[a]:+8.1f} .. {tt[b-1]:+8.1f} ms: {["off", "carrier leak", "signal"][st[a]]:12s} {np.median(L[a:b,0]):6.1f} dB (near carrier {np.median(L[a:b,1]):.1f})')
