# mt-wifi-sdr evidence (FINDINGS "TX"): every moment the transmitter went off on its own in an air_sweep.py recording, and where
# it falls in the 102.4 ms rhythm of the beacons on the channel (seen in the gaps).   cutoffs.py OUTDIR
import json, re, sys
import numpy as np
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
q = ix['seq'][:nk].astype(np.int64); dt = nb / fs; T = (q - q[0]) * dt + np.median(T - (q - q[0]) * dt)             # bank times from the count: no host jitter
fr = np.fft.fftfreq(nb, 1 / fs) - rx; win = np.hanning(nb).astype(np.float32); sig = np.abs(fr) < 1.5e6; wide = (np.abs(fr) > 2.5e6) & (np.abs(fr) < 4.8e6); L = np.empty(nk); W = np.empty(nk)
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int32) - 4096, (x & 0xfff).astype(np.int32)).astype(np.float32)
for a in range(0, nk, 256):
    x = np.asarray(w[a * nb:min(nk, a + 256) * nb]).reshape(-1, nb); z = s12(x) + 1j * s12(x >> 12); S = np.abs(np.fft.fft((z - z.mean(1, keepdims=True)) * win, axis=1)) ** 2
    L[a:a + len(x)] = 10 * np.log10(S[:, sig].sum(1)); W[a:a + len(x)] = 10 * np.log10(S[:, wide].sum(1))
on = L > 84; run = np.zeros(nk, bool); cuts = []; quiet = np.ones(nk, bool); dur = 0
for i, c in enumerate(B):
    t0, t1 = c['t1'] - c['us'] / 1e6, c['t1']; k1 = np.searchsorted(T, t1 - 0.004); k = np.searchsorted(T, t0 - 0.3)
    prev = B[i - 1]['t1'] + 0.03 if i else 0; k = max(k, np.searchsorted(T, prev)); quiet[k:np.searchsorted(T, t1 + 0.03)] = False
    s = np.flatnonzero(on[k:k1]); 
    if not len(s): print(f'burst {i}: never on'); continue
    s0 = k + s[0]; seg = on[s0:k1]; dur += len(seg) * dt; off = np.flatnonzero(~seg)
    # a cut: off for 5 banks in a row or until the end
    for j in off:
        if not seg[j:j + 5].any(): cuts.append((i, T[s0 + j], (T[s0 + j] - T[s0]) * 1e3, (T[s0 + j] - t0) * 1e3, bool(seg[j:].any()))); break
n0 = np.median(W[quiet]); ev = np.flatnonzero(quiet & (W > n0 + 4)); ev = ev[np.r_[True, np.diff(ev) > 2]] if len(ev) else ev; te = T[ev]; P = 0.1024
print(f'{out.split("/")[-1]}: {len(B)} bursts, {dur:.1f} s with the carrier on; {len(te)} other signals seen in {quiet.sum()*dt:.1f} s of gaps')
if len(te) > 4:
    ph = (te % P) / P * 2 * np.pi; h, _ = np.histogram(te % P * 1e3, np.arange(0, 103.4, 1)); tops = np.argsort(h)[::-1][:5]
    print('   phases in the 102.4 ms cycle with most signals: ' + ', '.join(f'{a}-{a+1} ms: {h[a]}' for a in tops) + f' (even spread: {len(te)/102.4:.1f})')
for i, t, a, b, back in cuts:
    d = (te - t + P / 2) % P - P / 2 if len(te) else np.array([np.nan]); near = np.sum(np.abs(d) < 0.001)
    print(f'   CUT in burst {i} {B[i]["name"]}: {a:.1f} ms after the carrier came on, {b:+.1f} ms from the first sample; at {t % P * 1e3:.1f} ms of the cycle; gap signals within 1 ms of that phase: {near}; comes back by itself: {back}')
