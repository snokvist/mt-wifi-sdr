#!/usr/bin/env python3
"""Do Wi-Fi frames switch the MT7922's transmitter off? After each dropout: is a Wi-Fi frame in the air, more often than by chance?
  wifi_drops.py OUTDIR      1.6 us steps: our signal's level (5803.5-5806.5 MHz) and 5791-5797 MHz (80 MHz Wi-Fi on channel 149 covers it)"""
import json, sys, numpy as np
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; N = 32; dt = N / fs
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r')
s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800; win = np.hanning(N).astype('f4'); f = np.fft.fftfreq(N, 1 / fs); cen = m.get('hw_centre_hz', m.get('centre_hz', 5800e6)); F = cen + f
tone = np.abs(F - 5805e6) < 1.6e6; wifi = (F > 5790.9e6) & (F < 5797.1e6); print('centre', cen / 1e6, 'rate', fs / 1e6, 'bins', tone.sum(), wifi.sum())
def levels(a, b):
    T, W = [], []
    for k in range(a, b, 128):
        x = np.asarray(w[k * nb:min(b, k + 128) * nb]); p = np.abs(np.fft.fft((s12(x) + 1j * s12(x >> 12)).astype('c8').reshape(-1, N) * win, axis=1)) ** 2
        T.append(p[:, tone].sum(1)); W.append(p[:, wifi].mean(1))
    return (10 * np.log10(np.concatenate(v) + 1) for v in (T, W))
def runs(g, least, join):                                  # [start, stop) of True runs, joined over short holes, at least so long
    e = np.flatnonzero(np.diff(np.r_[0, g.astype(np.int8), 0])); r = []
    for a, b in zip(e[::2], e[1::2]):
        if r and a - r[-1][1] <= join: r[-1][1] = b
        else: r.append([a, b])
    return np.array([x for x in r if x[1] - x[0] >= least]).reshape(-1, 2)
P = 65536 / 5e6; G = H = 0; occ_n = occ_d = 0.; onfr = kill = 0; air = 0.; rows = []
for i, c in enumerate(B):
    us = c['us'] / 1e6; t0 = c['t1'] - us; a, b = np.searchsorted(ix['t'], [t0 - 0.05, c['t1'] + 0.05]); T, W = map(np.array, levels(a, b)); T = 10 * np.log10(np.convolve(10 ** (T / 10), np.ones(8) / 8, 'same'))
    hi = np.median(T[len(T) // 4:len(T) * 3 // 4]); on = T > hi - 12; s = runs(on, 600, 25); s = s[0, 0] if len(s) else None
    if s is None: print(f'{i}: never on air'); continue
    t = min(len(T), s + int(us / dt)) - 60; off = runs(~on[s + 20:t], 25, 2) + s + 20                     # 40 us and longer, the burst's own end left out
    quiet = np.r_[W[:s - 200], W[t + 400:]]; foff = np.percentile(quiet, 20); fon = np.percentile(W[s:t][on[s:t]], 50); busy = np.zeros(len(W) + 1, bool)
    for x, y in runs(W > foff + 8, 10, 3): busy[x:y] = True                                                 # (only used where we are silent)
    idle = np.r_[busy[:s - 200], busy[t + 400:len(W)]]; occ_n += idle.sum(); occ_d += len(idle); hit = 0
    for x, y in off:
        h = busy[x + 8:min(y, x + 30)].any(); hit += h; m1 = x + 625
        if y > m1 + 100: occ_n += busy[m1:y - 12].sum(); occ_d += y - 12 - m1                                 # later than 1 ms into the gap: chance
        e = x
        while e < y and busy[e + 8]: e += 1
        rows.append(((x - s) * dt * 1e3, (y - x) * dt * 1e3, bool(h), W[x + 8:x + 18].mean() - foff, (e - x) * dt * 1e6, i))
    fr = runs((W > fon + 8) & on, 10, 3); fr = fr[(fr[:, 0] > s + 60) & (fr[:, 0] < t - 60)]; k = sum(any((off[:, 0] >= x - 5) & (off[:, 0] <= x + 60)) for x, _ in fr) if len(off) else 0
    onfr += len(fr); kill += k; G += len(off); H += hit; air += (t - s) * dt
    print(f'{i}: ours {hi:.0f} dB; beside it {fon:.0f} sending, {foff:.0f} silent; {len(off)} dropouts ({(off[:, 1] - off[:, 0]).sum() * dt * 1e3:.0f} ms), {hit} with a frame in the air just after; {len(fr)} strong frames while sending, {k} then a dropout')
o = occ_n / max(1, occ_d); print(f'all: {G} dropouts in {air:.0f} s; {H} with a frame just after; frames fill {o * 100:.2f} % of {occ_d * dt:.1f} s of silence, so by chance about {G * min(1, o + 22 * dt / 3e-4 * o):.1f}; {onfr} strong frames while sending, {kill} followed by a dropout')
for r in rows[:60]: print('  burst %d at %.3f ms, %.3f ms long: frame %s, level just after %+.0f dB, lasts %.0f us' % (r[5], r[0], r[1], 'YES' if r[2] else 'no', r[3], r[4]))
