#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Capture at each centre frequency and report what was received: noise floor, bursts, OFDM preambles
(L-STF: 0.8 us periodic) and the beacon grid (burst starts that repeat every 102.4 ms).
usage: band_check.py [--rate 40] [--gain L,P,D | --agc] [--secs 1] [--save DIR] MHZ [MHZ...]
Needs root for /dev/mt7921_sdr; run with python3 -I."""
import argparse
import fcntl
import os
import struct
import time

import numpy as np

START, STOP, INFO = 0x40085301, 0x5302, 0x80385303
GAIN, TUNE = 0x40105304, 0x40085305


def read_secs(fd, secs):
    buf, t0 = bytearray(), time.monotonic()
    while time.monotonic() - t0 < secs:
        buf += os.read(fd, 4 << 20)
    return bytes(buf)


def iq(raw):
    w = np.frombuffer(raw, '<u4')
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64), w


def report(mhz, fs, raw):
    x, w = iq(raw)
    n = int(fs * 1e-6)
    p = (np.abs(x[:len(x) // n * n].reshape(-1, n)) ** 2).mean(1)        # 1 us blocks
    floor = np.percentile(p, 10)
    on = p > 10 * floor                                                    # > 10 dB
    starts = np.flatnonzero(np.diff(on.astype(np.int8)) == 1) + 1
    ends = np.flatnonzero(np.diff(on.astype(np.int8)) == -1) + 1
    if len(ends) and len(starts) and ends[0] < starts[0]:
        ends = ends[1:]
    m = min(len(starts), len(ends))
    starts, lens = starts[:m], ends[:m] - starts[:m]
    keep = lens >= 20                                                      # >= 20 us: frames
    st = starts[keep]
    # L-STF: autocorrelation at 0.8 us, over 3.2 us, at each frame start
    L = int(round(0.8e-6 * fs))
    stf = 0
    for s in st:
        seg = x[s * n: s * n + 6 * L]
        if len(seg) == 6 * L:
            a = np.abs(np.vdot(seg[:-L], seg[L:])) / (np.vdot(seg, seg).real + 1e-9)
            stf += a > 0.7
    # beacon grid: frame starts modulo 102.4 ms, 0.2 ms bins; a bin holding one start per interval
    period = 102400
    hist = np.bincount((st % period) // 200, minlength=period // 200)
    intervals = len(p) / period
    best = hist.max() if len(hist) else 0
    zeros = np.count_nonzero(w == 0)
    print(f'{mhz} MHz: floor {10 * np.log10(floor + 1e-9):5.1f} dB, frames>=20us {len(st):5d}, '
          f'L-STF {stf:5d}, beacon-grid bin {best} of {intervals:.1f} intervals, '
          f'busy {on.mean() * 100:4.1f} %, zero words {zeros}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mhz', type=float, nargs='+')
    ap.add_argument('--rate', type=int, default=40)
    ap.add_argument('--gain', default='4,9,12')
    ap.add_argument('--agc', action='store_true')
    ap.add_argument('--secs', type=float, default=1.0)
    ap.add_argument('--save')
    a = ap.parse_args()
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    try:
        g = (0, 0, 0, 0) if a.agc else (1, *map(int, a.gain.split(',')))
        for mhz in a.mhz:
            hz = int(round(mhz * 1e6))
            fcntl.ioctl(fd, START, struct.pack('<II', a.rate, int(round(mhz))))
            fcntl.ioctl(fd, TUNE, struct.pack('<Q', hz))
            fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', *g))
            read_secs(fd, 0.2)
            raw = read_secs(fd, a.secs)
            fcntl.ioctl(fd, STOP)
            while os.read(fd, 4 << 20):
                pass
            if a.save:
                open(os.path.join(a.save, f'{mhz:g}_{a.rate}.bin'), 'wb').write(raw[:64 << 20])
            report(mhz, a.rate * 1e6, raw)
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
