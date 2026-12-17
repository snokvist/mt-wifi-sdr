#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Same report for an MT7922 capture (raw u32 words, bench_run.py --save) and a wifi-sdr capture
(PREFIX.cs16: int16 I,Q): noise floor, frames >= 20 us, L-STF, beacon grid, busy share, and the
power of the strongest beacon-grid frames over the floor. Also a spectrum PNG of both, if --png.
usage: bench_compare.py --rate 40 --mt FILE --rtl PREFIX.cs16 [--png OUT]"""
import argparse

import numpy as np


def load_mt(path):
    w = np.fromfile(path, '<u4')
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192, int(np.count_nonzero(w == 0))


def load_rtl(path):
    s = np.fromfile(path, '<i2').astype(np.float32).reshape(-1, 2)
    x = (s[:, 0] + 1j * s[:, 1]).astype(np.complex64) / 32768
    return x, int(np.count_nonzero((s[:, 0] == 0) & (s[:, 1] == 0)))


def report(name, x, zeros, fs):
    n = int(fs * 1e-6)
    p = (np.abs(x[:len(x) // n * n].reshape(-1, n)) ** 2).mean(1)        # 1 us blocks
    floor = np.percentile(p, 10)
    on = p > 10 * floor
    d = np.diff(on.astype(np.int8))
    starts, ends = np.flatnonzero(d == 1) + 1, np.flatnonzero(d == -1) + 1
    if len(ends) and len(starts) and ends[0] < starts[0]:
        ends = ends[1:]
    m = min(len(starts), len(ends))
    starts, ends = starts[:m], ends[:m]
    keep = ends - starts >= 20
    st, en = starts[keep], ends[keep]
    L = int(round(0.8e-6 * fs))
    stf = 0
    for s in st:
        seg = x[s * n: s * n + 6 * L]
        if len(seg) == 6 * L:
            stf += np.abs(np.vdot(seg[:-L], seg[L:])) / (np.vdot(seg, seg).real + 1e-12) > 0.7
    period = 102400
    bins = (st % period) // 200
    hist = np.bincount(bins, minlength=period // 200)
    b = int(hist.argmax()) if len(hist) else 0
    sel = np.flatnonzero(bins == b)
    snr = [10 * np.log10(p[st[k] + 2:en[k] - 2].mean() / floor) for k in sel if en[k] - st[k] > 6]
    print(f'{name}: {len(x) / fs:.2f} s, floor {10 * np.log10(floor):6.1f} dBFS, frames>=20us {len(st):5d}, '
          f'L-STF {stf:5d} ({stf / max(len(st), 1) * 100:3.0f} %), beacon bin {hist[b]} of '
          f'{len(p) / period:.1f} intervals, beacon SNR median {np.median(snr) if snr else float("nan"):5.1f} dB, '
          f'busy {on.mean() * 100:4.1f} %, zero samples {zeros}')


def psd(x, fs, nfft=1024):
    k = len(x) // nfft
    X = np.fft.fftshift(np.fft.fft(x[:k * nfft].reshape(k, nfft) * np.hanning(nfft), axis=1), axes=1)
    pw = (np.abs(X) ** 2).mean(0)
    return np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) / 1e6, 10 * np.log10(pw / np.median(pw))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rate', type=float, default=40)
    ap.add_argument('--mt', required=True)
    ap.add_argument('--rtl', required=True)
    ap.add_argument('--png')
    ap.add_argument('--title', default='')
    a = ap.parse_args()
    fs = a.rate * 1e6
    xm, zm = load_mt(a.mt)
    xr, zr = load_rtl(a.rtl)
    report('MT7922 ', xm, zm, fs)
    report('RTL8812BU', xr, zr, fs)
    if a.png:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(9, 4))
        for x, lab in ((xm, 'MT7922'), (xr, 'RTL8812BU')):
            f, s = psd(x, fs)
            ax.plot(f, s, lw=1, label=lab)
        ax.set_xlabel('offset from centre (MHz)')
        ax.set_ylabel('dB over median bin')
        ax.set_title(a.title)
        ax.grid(alpha=.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(a.png, dpi=110)


if __name__ == '__main__':
    main()
