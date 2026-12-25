# The rate conversion of tools/sdr_tx.py, on the PC only.   python3 -I convert.py TOOLS_DIR
import sys, time; from fractions import Fraction; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
for r, top in ((1e6, 7.53e6), (2.5e6, 7.53e6), (5e6, 7.53e6), (5e6, 5.85e6), (4e6, 5.85e6), (7.5e6, 7.53e6), (5.85e6, 5.85e6), (48e3, 5.85e6), (6.1e6, 7.53e6)): f = T.ratio(r, top); print(f'{r / 1e6} -> {float(r * f) / 1e6:.4f} MS/s, {f}', end='; ')
print(); rng = np.random.default_rng(3)
for rate, top in ((2.5e6, 7.53e6), (5e6, 7.53e6), (5e6, 5.85e6), (1e6, 5.85e6)):
    f = T.ratio(rate, top); out = float(rate * f); n = 210000; F = np.fft.fft(rng.normal(size=n) + 1j * rng.normal(size=n)); fr = np.fft.fftfreq(n); F[abs(fr) > .42] = 0; x = np.fft.ifft(F) * np.hanning(n); x *= 6000 / x.std()
    d = np.round(np.stack([x.real, x.imag], 1)).astype('<i2').tobytes(); t = time.process_time(); whole = T.Shaper(f)(d, last=True); t = time.process_time() - t
    s = T.Shaper(f); parts = []; k = 0
    while k < len(d): m = 4 * int(rng.integers(1, 9000)); parts.append(d[k:k + m]); k += m
    same = b''.join(T.shaped(parts, s)) == whole; y = np.frombuffer(whole, '<i2').astype(float); y = y[::2] + 1j * y[1::2]
    # what a perfect receiver hears of the held samples in the signal's band, against the input: by Fourier transform on the common grid
    N = len(y); Y = np.fft.fft(y); g = np.fft.fftfreq(N, 1 / out); H = np.sinc(g / out); X = np.fft.fft(np.frombuffer(d, '<i2').astype(float).reshape(-1, 2) @ [1, 1j]); fx = np.fft.fftfreq(n, 1 / rate)
    ok = abs(N - n * f) < 1; e = np.nan
    if N == n * f: b = abs(fx) < .4 * rate; k = np.round(fx[b] * N / out).astype(int); A = (Y * H)[k] / float(f); e = 10 * np.log10((abs(A - X[b]) ** 2).sum() / (abs(X[b]) ** 2).sum())
    P = abs(Y) ** 2; print(f'{rate / 1e6} -> {out / 1e6:.3f}: {N} samples ({"right" if ok else "WRONG"}), in pieces the same: {same}, error in band after the hold {e:.1f} dB, leftover beyond 0.58 of the rate {10 * np.log10(P[abs(g) > .585 * rate].sum() / P.sum()):.1f} dB, {t * rate / n * 100:.0f} % of a CPU, clipped {s.clipped}')
print(T.level(0), T.level(9.5), T.level(3), T.level(-20)); q = np.frombuffer(T.Shaper(Fraction(1), -20)(np.array([1000, -1000], '<i2').tobytes()), '<i2'); print(q)
# the filter by itself
for f in (Fraction(3), Fraction(3, 2), Fraction(7, 6), Fraction(11, 2)):
    s = T.Shaper(f); h = s.h / f.numerator; N = 1 << 18; H = abs(np.fft.rfft(h, N)); fr = np.arange(len(H)) / N * f.numerator      # in units of the input rate
    hold = np.sinc(fr / float(f)); p = fr <= .42; q = fr >= .58; r = 20 * np.log10(H[p] * hold[p]); x = np.random.default_rng(1).integers(-9000, 9000, 1 << 19, dtype=np.int16).tobytes(); s(x)
    t = time.process_time(); [s(x) for _ in range(8)]; t = time.process_time() - t; n = 8 * (1 << 18)
    print(f'x{f}: ripple in band after the hold {r.min():+.3f}..{r.max():+.3f} dB, copies suppressed {-20 * np.log10(H[q].max()):.0f} dB, {n * float(f) / t / 1e6:.0f} M output samples/s of CPU, so {7.5e6 / (n * float(f) / t) * 100:.0f} % of a CPU at 7.5 MS/s')
# packets
rng = np.random.default_rng(5); b = lambda n: rng.integers(-9000, 9000, 2 * n, dtype='<i2').tobytes(); A, B, C = b(700), b(1500), b(300000)
s = T.Shaper(Fraction(3)); s.whole = True; one = T.Shaper(Fraction(3)); out = list(T.shaped([A[:800], A[800:], None, B, None, C[:400000], C[400000:], None, A], s))
want = [one(x, last=True) for x in (A, B, C, A)]
print('pieces', [len(o) // 4 for o in out], '; short packets whole:', out[0] == want[0], out[1] == want[1], out[-1] == want[3], '; the long one:', b''.join(out[2:-1]) == want[2], 'shortest piece of it', min(len(o) // 4 for o in out[2:-1]))
