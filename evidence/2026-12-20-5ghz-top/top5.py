#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Does the LO land right at the top of 5 GHz (5805-5945 MHz)? Receive only, no signal needed: the card's own lines at
n x 40 MHz (5800, 5840, 5880, 5920) have to show at their place from several centres. On the MT7922 also with the VCO codes the
driver wrote before (its line through 5805 and 5825 MHz, which lie on two VCOs).
usage: sudo python3 -I top5.py        (top5.py --selftest: the line finder on made-up samples, no card)"""
import fcntl, os, struct, sys, time
import numpy as np
START, STOP, INFO, GAIN, TUNE, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40085305, 0x40045306
RF = '/sys/kernel/debug/mt7921_sdr/rf'
N = 1 << 16                                     # 610 Hz bins at 40 MS/s


def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192


def look(x, f):
    """floor (dBFS a sample), and for each 40 MHz line inside +-17 MHz: dB over the median bin within 60 kHz, its offset (kHz)"""
    k = len(x) // N
    S = (np.abs(np.fft.fftshift(np.fft.fft(x[:k * N].reshape(k, N) * np.hanning(N), axis=1), axes=1)) ** 2).mean(0)
    fr = f + np.fft.fftshift(np.fft.fftfreq(N, 1 / 40e6)) / 1e6
    out = []
    for n in range(int(np.ceil((f - 17) / 40)), int((f + 17) // 40) + 1):
        if abs(n * 40 - f) < 1:
            continue                            # under the DC line
        near = np.flatnonzero(abs(fr - n * 40) < 0.06); around = (abs(fr - n * 40) < 1) & (abs(fr - n * 40) > 0.1)
        i = near[S[near].argmax()]
        out.append((n * 40, 10 * np.log10(S[i] / np.median(S[around])), (fr[i] - n * 40) * 1e3))
    return 10 * np.log10(np.median((abs(x[:k * N]) ** 2).reshape(-1, 64).mean(1)) + 1e-12), out


def text(r):
    return f'floor {r[0]:6.1f} dBFS  ' + (', '.join(f'{n} MHz {d:+5.1f} dB at {o:+.1f} kHz' for n, d, o in r[1]) or 'no line in the span')


def selftest():
    g = np.random.default_rng(1); t = np.arange(40 * N) / 40e6
    noise = 0.01 * (g.standard_normal(len(t)) + 1j * g.standard_normal(len(t)))
    for f, off, want in ((5830, 0, True), (5850, 0, True), (5830, 0.5, False)):    # off: an LO 500 kHz wrong
        r = look((noise + 0.0007 * np.exp(2j * np.pi * (5840 + off - f) * 1e6 * t)).astype(np.complex64), f)
        assert (r[1][0][1] > 10 and abs(r[1][0][2]) < 1) == want, r
        print('ok  ', f, off, text(r))


def main():
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    rd = lambda p, a: (open(RF, 'w').write(f'{p} {a:x}'), int(open(RF).read().split()[1], 16))[1]

    def wr(p, a, v):
        with open(RF, 'w') as h: h.write(f'{p} {a:x} {v:x}')

    def info():
        i = struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, INFO, bytes(56))); return i[2:5]          # drops, seq gaps, device gaps

    def read(secs, skip=0.1):
        b = bytearray(); t0 = time.monotonic()
        while (t := time.monotonic() - t0) < skip + secs:
            r = os.read(fd, 4 << 20)
            if t > skip: b += r
        return iq(np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4'))

    mt7922 = open('/sys/module/mt7921_common/parameters/sdr').read().strip() == 'Y' and os.path.exists('/sys/bus/pci/devices/0000:02:00.0') \
        and open('/sys/bus/pci/devices/0000:02:00.0/device').read().strip() == '0x0616'
    old = lambda f, a, b: max(0, min(2047, a + int((b - a) * (f - 5805) / 20)))
    try:
        fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
        fcntl.ioctl(fd, START, struct.pack('<II', 40, 5790)); g0 = info()
        for f in (5790, 5810, 5814, 5816, 5825, 5830, 5835, 5845, 5850, 5855, 5865, 5870, 5885, 5890, 5895, 5905, 5910, 5915, 5917, 5924, 5925, 5930, 5935, 5945):
            try: fcntl.ioctl(fd, TUNE, struct.pack('<Q', f * 10**6))
            except OSError as e: print(f'{f}: tune failed, {e}', flush=True); continue
            print(f'{f}: {text(look(read(0.4), f))}' + (f'  code {rd(1, 0xc04) >> 21}' if mt7922 else f'  calibration {rd(0, 0xd74) >> 16:04x}'), flush=True)
            if mt7922 and f in (5810, 5814, 5830, 5835, 5845, 5850):
                word = rd(1, 0xc28) & 0x3fffffff
                wr(1, 0xc04, old(f, 1105, 1769) << 21 | 0x3450); wr(1, 0xc08, old(f, 1125, 1769) << 21); wr(1, 0xc68, 0x80000000 | word)
                print(f'   old codes {old(f, 1105, 1769)}: {text(look(read(0.4), f))}', flush=True)
        for f in (5180, 5830, 5500, 5917, 5180):            # hops back and forth
            fcntl.ioctl(fd, TUNE, struct.pack('<Q', f * 10**6)); print(f'hop {f}: {text(look(read(0.3), f))}', flush=True)
        print('drops (B: this script reads nothing while it calculates), seq gaps, device gaps since the last band change:', [a - b for a, b in zip(info(), g0)])
        fcntl.ioctl(fd, STOP)
    finally:
        os.close(fd)


selftest() if '--selftest' in sys.argv else main()
