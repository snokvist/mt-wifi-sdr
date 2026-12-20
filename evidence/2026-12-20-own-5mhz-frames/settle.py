# mt-wifi-sdr evidence, settle.py OUT : carrier frequency, level and signal quality along each legacy frame, from the recording. Offline.
import json, os, sys, numpy as np
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else '.'); from rec import Rec, NB, FS
from scipy.signal import resample_poly, firwin
O = sys.argv[1]; J = json.load(open(O + '/log.json')); m = dict(J['marks']); r = Rec(O); t = r.t[:r.n]; TAPS = firwin(321, 2.4e6, fs=FS); ms = [x for _, x in J['marks']]
LT = np.array([0,1,-1,-1,1,1,-1,1,-1,1,-1,-1,-1,-1,-1,1,1,-1,-1,1,-1,1,-1,1,1,1,1,0,0,0,0,0,0,0,0,0,0,0,1,1,-1,-1,1,1,-1,1,-1,1,1,1,1,1,1,-1,-1,1,1,-1,1,-1,1,1,1,1]); U = np.flatnonzero(LT); PIL = [7, 21, 43, 57]; DAT = [k for k in U if k not in PIL]
PP = np.array([1,1,1,-1]); lt = np.fft.ifft(LT) * 8                                        # pilots at 7, 21, 43 (-21), 57 (-7): 1, -1, 1, 1 -> set below
PILV = {7: 1, 21: -1, 43: 1, 57: 1}
for k0, n, kind, v in J['sent']:
    if kind != 'OFDM': continue
    e = min([x for x in ms if x > m[f'{kind} {v}']] + [m[f'{kind} {v}'] + .5]); i, j = np.searchsorted(t, [m[f'{kind} {v}'] - .01, e]); z = np.concatenate([r.z(k) for k in range(i, j)]); z = z * np.array([1, -1j, -1, 1j], np.complex64)[np.arange(len(z)) % 4]
    x = resample_poly(z, 1, 8, window=TAPS); p = np.convolve(abs(x) ** 2, np.ones(16) / 16, 'same'); on = p > 10 ** -3; ed = np.flatnonzero(np.diff(np.r_[0, on, 0])); B = [(a, b) for a, b in zip(ed[::2], ed[1::2]) if b - a > 300]; R = {0: [], 1: []}; last = None
    for a, b in B:
        seg = x[max(0, a - 40):b + 40]; f0 = np.angle(np.sum(seg[60:160] * np.conj(seg[76:176]))) / (2 * np.pi * 16) * -1      # short training: period 16
        s = seg * np.exp(-2j * np.pi * f0 * np.arange(len(seg))); c = abs(np.correlate(s[:400], lt, 'valid')); q = c[:-64] + c[64:]; st = int(q.argmax())   # first long training symbol
        f1 = np.angle(np.sum(np.conj(s[st:st + 64]) * s[st + 64:st + 128])) / (2 * np.pi * 64); s = s * np.exp(-2j * np.pi * f1 * np.arange(len(s))); st -= 3
        Hh = (np.fft.fft(s[st:st + 64]) + np.fft.fft(s[st + 64:st + 128]))[U] / 2 / LT[U]; h = np.ones(64, complex); h[U] = Hh; N = (b - a - 340) // 80; E = []; C = []; A = []
        for q in range(min(N, 400)):
            o = st + 128 + 80 * q; y = s[o:o + 80]
            if len(y) < 80: break
            C.append(np.angle(np.sum(np.conj(y[4:15]) * y[68:79])) / (2 * np.pi * 64) * 5e6); Y = np.fft.fft(y[16:80]) / h; pv = np.array([Y[k] * PILV[k] for k in PIL]); g = pv.mean(); Y = Y / g; d = Y[DAT]; A.append(abs(g))
            pts = {12: [1, -1], 24: np.array([1 + 1j, 1 - 1j, -1 + 1j, -1 - 1j]) / 2 ** .5, 48: np.array([a1 + 1j * b1 for a1 in (-3, -1, 1, 3) for b1 in (-3, -1, 1, 3)]) / 10 ** .5}[v if q else 12]
            d1 = min((np.mean(np.min(abs(sg * d[:, None] - np.array(pts)[None]), 1) ** 2) for sg in (1, -1))); E.append(d1)
        idle = (a - last) / 5 if last else 0; last = b; R[int(b - a > 5 * (900 if v == 24 else 700 if v == 48 else 2000))].append((np.array(C), np.array(E), (f0 + f1) * 5e6, idle, np.array(A)))
    for L, nm in ((0, 'short'), (1, 'long')):
        if not R[L]: continue
        k = min(len(a[0]) for a in R[L]); c = np.array([a[0][:k] for a in R[L]]); E = np.array([a[1][:k] for a in R[L]]); G = np.array([a[4][:k] for a in R[L]]); pk = [0, 1, 2, 4, 8, 16, 32, 64, 128]; pk = [q for q in pk if q < k]
        print(f'{kind} {v} {nm}: {len(R[L])} frames, pause before {np.median([a[3] for a in R[L]]):.0f} us, frequency {np.median([a[2] for a in R[L]]) / 1e3:+.1f} kHz'); print('   symbol           ', ' '.join(f'{q:6d}' for q in pk)); print('   frequency left Hz', ' '.join(f'{np.median(c[:, q]):6.0f}' for q in pk)); print('   pilot level      ', ' '.join(f'{np.median(G[:, q]):6.2f}' for q in pk)); print('   error vector dB  ', ' '.join(f'{10 * np.log10(np.median(E[:, q])):6.1f}' for q in pk))
