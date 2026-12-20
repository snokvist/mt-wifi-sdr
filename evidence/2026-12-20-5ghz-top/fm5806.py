#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Is an analog FM video transmitter at 5806 MHz received on frequency from a given centre? Receive only; makes no picture.
usage: python3 -I fm5806.py FILE.cs16 FS_MHZ CENTRE_MHZ   (wsdr_rxtest --dump)      fm5806.py --selftest
Prints: level of the channel, channel over the span's quiet part, the sync tip's frequency (the lowest plateau of the FM video, a mark
that doesn't move with the picture), and how strongly the demodulated video repeats each line (1 = fully)."""
import sys
import numpy as np
BW = 18e6


def look(x, fs, centre, tx=5806e6):
    n = len(x) // 8192 * 8192; x = x[:n] - x[:n].mean()
    X = np.fft.fft(x); f = np.fft.fftfreq(n, 1 / fs); P = abs(X) ** 2 / n ** 2
    off = tx - centre; d = abs(f - off)
    if abs(off) + BW / 2 > fs * .5: return None
    chan = P[d < BW / 2].sum()
    b = np.array([np.median(P[(f >= a) & (f < a + 1e6)]) for a in np.arange(-.43 * fs, .43 * fs - 1e6, 1e6) if abs(a + 5e5 - off) > 12e6] or [np.nan])
    noise = np.median(b) / np.log(2) * (d < BW / 2).sum()
    y = np.fft.ifft(np.roll(np.where(d < BW / 2, X, 0), -round(off * n / fs)))
    v = np.angle(y[1:] * y[:-1].conj()) * fs / 2 / np.pi
    k = max(1, round(fs / 4e6)); v = v[:len(v) // k * k].reshape(-1, k).mean(1); fv = fs / k        # ~4 MHz wide video
    h, e = np.histogram(v, np.arange(-9e6, 9e6, 5e4)); h = np.convolve(h, np.ones(3), 'same'); c = np.cumsum(h) / h.sum()
    i = np.flatnonzero((c > .005) & (c < .2)); i = i[(h[i] >= h[i - 1]) & (h[i] >= h[i + 1]) & (h[i] > .4 * h[i].max())][0]; tip = e[i] + 25e3
    v = np.clip(v - np.median(v), -6e6, 6e6); N = 1 << int(np.log2(len(v))); V = abs(np.fft.fft(v[:N], 2 * N)) ** 2; a = np.fft.ifft(V).real
    lags = np.arange(int(fv * 63e-6), int(fv * 64.6e-6) + 1); i = lags[a[lags].argmax()]
    return 10 * np.log10(chan / 32768 ** 2), 10 * np.log10(chan / noise), tip / 1e6, a[i] / a[0] * N / (N - i)


def text(r):
    return 'channel not whole inside the span' if r is None else f'level {r[0]:6.1f} dBFS, {r[1]:5.1f} dB over noise, sync tip at {r[2]:+.2f} MHz, line repeat {r[3]:.2f}'


def selftest():
    g = np.random.default_rng(1); fs = 80e6; t = np.arange(1 << 23) / fs
    ph = (t * 15734.26) % 1; pic = np.where(ph < .074, -2.0e6, np.where(ph < .17, -.8e6, 2e6 * np.sin(40 * ph) ** 2))
    for centre, err, snr in ((5806, 0, 1), (5830, 0, 1), (5830, .5e6, 1), (5830, 0, 0)):
        z = snr * .05 * np.exp(2j * np.pi * np.cumsum(pic + 5806e6 - centre * 1e6 + err) / fs) + .01 * (g.standard_normal(len(t)) + 1j * g.standard_normal(len(t)))
        r = look((z * 32768).astype(np.complex64), fs, centre * 1e6); print(centre, err, snr, text(r))
        assert (abs(r[2] + 2 - err / 1e6) < .12 and r[3] > .6) if snr else r[3] < .1, r


if '--selftest' in sys.argv: selftest(); sys.exit()
p, fs, c = sys.argv[1], float(sys.argv[2]) * 1e6, float(sys.argv[3]) * 1e6
x = np.fromfile(p, '<i2', count=2 * int(fs * .2)).astype('f4').view('c8')
print(text(look(x, fs, c)))
