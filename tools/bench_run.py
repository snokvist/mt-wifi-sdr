#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stream for SECS seconds at one centre and report what the driver counted (bytes, drops, seq/device
gaps, all-zero words); --save FILE keeps the first --keep seconds as raw words (u32 LE, I<<16|Q, 14-bit).
usage: bench_run.py [--rate 40] [--gain L,P,D | --agc] [--secs 60] [--save FILE --keep 5] MHZ
Needs root for /dev/mt7921_sdr; run with python3 -I."""
import argparse
import fcntl
import os
import struct
import time

START, STOP, INFO = 0x40085301, 0x5302, 0x80385303
GAIN, TUNE = 0x40105304, 0x40085305


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mhz', type=float)
    ap.add_argument('--rate', type=int, default=40)
    ap.add_argument('--gain', default='4,9,12')
    ap.add_argument('--agc', action='store_true')
    ap.add_argument('--secs', type=float, default=60)
    ap.add_argument('--save')
    ap.add_argument('--keep', type=float, default=5)
    a = ap.parse_args()
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    out = open(a.save, 'wb') if a.save else None
    keep = int(a.keep * a.rate * 4e6)
    g = (0, 0, 0, 0) if a.agc else (1, *map(int, a.gain.split(',')))
    total = zeros = kept = 0
    try:
        fcntl.ioctl(fd, START, struct.pack('<II', a.rate, int(round(a.mhz))))
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', int(round(a.mhz * 1e6))))
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', *g))
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.secs:
            b = os.read(fd, 4 << 20)
            total += len(b)
            zeros += b.count(b'\0\0\0\0')          # approximate: counts aligned and unaligned runs
            if out and kept < keep:
                out.write(b[:keep - kept])
                kept += min(len(b), keep - kept)
        dt = time.monotonic() - t0
        info = fcntl.ioctl(fd, INFO, bytes(56))
        fcntl.ioctl(fd, STOP)
        while os.read(fd, 4 << 20):
            pass
    finally:
        os.close(fd)
        if out:
            out.close()
    pk, by, drops, seqg, devg, badl, _, rate, freq = struct.unpack_from('<QQQIIIIII', info)
    print(f'{a.mhz:g} MHz {a.rate} MS/s {dt:.1f} s: read {total / dt / 1e6:.1f} MB/s '
          f'({total / dt / 4 / a.rate / 1e6 * 100:.2f} % of the rate), drops {drops} B, seq gaps {seqg}, '
          f'device gaps {devg}, bad len {badl}, zero-word runs ~{zeros}')


if __name__ == '__main__':
    main()
