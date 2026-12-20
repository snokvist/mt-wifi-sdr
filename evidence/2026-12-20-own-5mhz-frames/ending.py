# mt-wifi-sdr evidence, ending.py OUT SHORT LONG : is the last symbol of each legacy frame whole? Level and error vector of the last symbols, and how much data they carry. Offline.
import os, sys, numpy as np
src = open(os.path.dirname(os.path.abspath(__file__)) + '/settle.py').read(); head, loop = src.split("for k0, n, kind, v in J['sent']:")
exec(head); import math; SHORT, LONG = int(sys.argv[2]), int(sys.argv[3]); BIT = {r: 2 * r for r in (12, 24, 48, 72, 96, 108)}
chk = lambda L, N: ((16 + 8 * L) % N, N)
for k0, n, kind, v in J['sent']:
    if kind != 'OFDM': continue
    e = min([x for x in ms if x > m[f'{kind} {v}']] + [m[f'{kind} {v}'] + .5]); i, j = np.searchsorted(t, [m[f'{kind} {v}'] - .01, e]); z = np.concatenate([r.z(k) for k in range(i, j)]); z = z * np.array([1, -1j, -1, 1j], np.complex64)[np.arange(len(z)) % 4]
    x = resample_poly(z, 1, 8, window=TAPS); p = np.convolve(abs(x) ** 2, np.ones(16) / 16, 'same'); on = p > 10 ** -3.6; ed = np.flatnonzero(np.diff(np.r_[0, on, 0])); B = [(a, b) for a, b in zip(ed[::2], ed[1::2]) if b - a > 300]
    for q, size in ((0, SHORT), (1, LONG)):
        N = math.ceil((22 + 8 * size) / BIT[v]); want = 400 + 80 * N; F = [b for b in B if abs(b[1] - b[0] - want) < 120]; D = []; V = []
        for a, b in F:
            seg = x[max(0, a - 40):b + 200]; f0 = -np.angle(np.sum(seg[60:160] * np.conj(seg[76:176]))) / (2 * np.pi * 16); s = seg * np.exp(-2j * np.pi * f0 * np.arange(len(seg))); c = abs(np.correlate(s[:400], lt, 'valid')); st = int((c[:-64] + c[64:]).argmax())
            o = st + 128 + 80                                                          # end of the long training, then SIGNAL, then N symbols
            P = np.array([np.mean(abs(s[o + 80 * w + 5 * u:o + 80 * w + 5 * u + 5]) ** 2) for w in range(N - 2, N + 1) for u in range(16) if o + 80 * w + 5 * u + 5 <= len(s)]); D.append(10 * np.log10(P[:48] / np.mean(abs(s[o:o + 800]) ** 2)))
        if not D: print(v, size, 'no frames'); continue
        M = np.median(np.array([d[:48] for d in D if len(d) >= 48]), 0); cut = np.flatnonzero(M[16:] < -6); used = (16 + 8 * size) - BIT[v] * (N - 1)
        print(f'OFDM {v}, {size} bytes: {len(D)} frames of {N} symbols; the last one carries {max(0, used)} bits of the frame (of {BIT[v]}); level in steps of 1 us, last symbol: ' + ' '.join(f'{u:.0f}' for u in M[16:32]) + ' | after it: ' + ' '.join(f'{u:.0f}' for u in M[32:38]))
