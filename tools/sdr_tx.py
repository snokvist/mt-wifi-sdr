#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Transmit I/Q samples with the MT7922 (chain 0; owner-approved tests only). SDR mode must be up with SDR_TX=1.

usage: sdr_tx.py FILE.cs16 RATE [SECONDS [GAIN [MHZ]]] [options]  from a file; without SECONDS its first 8 s
       ... | sdr_tx.py - RATE SECONDS [GAIN [MHZ]] [options]      from stdin: continuous if the samples keep coming, silence while there are
                                                                  none. SECONDS of samples at most; 0: until stdin or the file ends
Samples: interleaved little-endian int16 I, Q; GAIN: 0 (default) to 80, 0.12 dB each; MHZ: 2422, 2437, 2452, 5745, 5765, 5785, 5805 (default) or 5825
RATE: of the samples given. They are brought to up to 5.5 MS/s, or 7.53 if SDR mode is up with SDR_TX_FAST=1 as well (the chip's
bus overclocked while transmitting; MT7921: 3.95 and 5.33), as the copies of the signal beside it are weaker and further away then. Signals up to
84 % of RATE wide. Needs scipy.
  --packets     stdin has packets with pauses between them: what comes without a pause of 2 ms goes out in one piece. Without it the last 16
                samples before a pause stay in the filter until more come
  --as-is       send at RATE itself (50000 to 5850000, or 7530000; MT7921: 3950000, or 5850000), without a filter (then the band falls off by up to 1.5 dB at its edges, as
                samples are held)
  --db DB       level instead of GAIN: 0 is GAIN 0, up to +9.5 is GAIN, below 0 smaller samples (the carrier and the rounding stay).
                Tested with full samples up to +6; above that only with samples up to a quarter of full scale
The carrier: tools/tx_null.py takes it off, once after each start of SDR mode.
Runs on CPUs without busy interrupts at its start, unless taskset has chosen some.
"""
import argparse, ctypes, fcntl, os, select, struct, sys, time
from fractions import Fraction
TUNE, TX, TX_GAIN, FMT = 0x40085305, 0xc0285307, 0x40045309, '<Q8I'          # struct mt7921_sdr_tx
TX_START, TX_STOP, RES = 0x4004530a, 0x8018530b, '<Q4I'                      # struct mt7921_sdr_tx_result
END = {0: 'not started', 1: 'all played', 2: 'stopped', 3: 'time limit, or too late', 4: 'fed too slowly', 5: 'no cycle counter', 6: 'nothing to send for 10 s', 7: 'the transmitter went off'}


def quiet_cpus():
    """The CPUs whose cores serve no busy device, but at least two: interrupts go before any thread, so where a USB receiver's
    are served the card is fed too late."""
    def irqs():
        rows = [l.split() for l in open('/proc/interrupts')]
        return {int(c[3:]): sum(int(r[1 + k]) for r in rows[1:] if r[0][:-1].isdigit()) for k, c in enumerate(rows[0])}
    a = irqs(); time.sleep(.2); b = irqs(); cores = {}; keep = []
    for c in b: cores.setdefault(open(f'/sys/devices/system/cpu/cpu{c}/topology/core_cpus_list').read(), []).append(c)
    for rate, cpus in sorted((sum(b[c] - a.get(c, 0) for c in cs) / .2, cs) for cs in cores.values()):
        if rate < 300 or len(keep) < 2: keep += cpus
    return keep


def burst(data, rate, gain=0, dev='/dev/mt7921_sdr', mhz=5805):
    """data: int16 I, Q as bytes. Returns the result fields and the errno (0: fine).
    Python repeats an interrupted ioctl: a signal handler that returns makes the burst start again."""
    b = (ctypes.c_char * len(data)).from_buffer_copy(data)
    fd = os.open(dev, os.O_RDWR)
    try:
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', round(mhz * 1000000)))
        if gain: fcntl.ioctl(fd, TX_GAIN, struct.pack('<I', gain))         # (0 after every open)
        a = bytearray(struct.pack(FMT, ctypes.addressof(b), len(data) // 4, int(rate), 0, 0, 0, 0, 0, 0)); err = 0
        try: fcntl.ioctl(fd, TX, a, True)
        except OSError as e: err = e.errno
    finally: os.close(fd)
    return dict(zip(('played', 'us', 'end', 'late', 'ring_low', 'restarts'), struct.unpack(FMT, a)[3:]), errno=err)


def stream(packets, rate, gain=0, dev='/dev/mt7921_sdr', mhz=5805):
    """packets: an iterable of int16 I, Q as bytes, sent as they come; each one up to 131072 samples goes out without a gap
    inside. If the PC was held up and the card ran out of samples (end 4), after 10 s without any (6), or if the transmitter went
    off by itself (7), the stream starts again. Returns the result fields summed up, the errno and the cuts: how often
    samples written were lost (by end 4 or 7, up to about 0.07 s at 5 MS/s, or a packet written just as the 10 s were over)."""
    fd = os.open(dev, os.O_RDWR); res = dict(samples=0, end=0, gaps=0, late=0, ring_low=1 << 30, cuts=0, errno=0); running = False; written = 0

    def start():
        nonlocal running, written
        fcntl.ioctl(fd, TX_START, struct.pack('<I', int(rate))); running = True; written = 0

    def stop():
        nonlocal running
        a = bytearray(struct.calcsize(RES)); running = False
        try: fcntl.ioctl(fd, TX_STOP, a, True)
        except OSError as e: res['errno'] = e.errno
        n, res['end'], gaps, late, low = struct.unpack(RES, a)
        res['samples'] += n; res['gaps'] += gaps; res['late'] += late; res['ring_low'] = min(res['ring_low'], low); res['cuts'] += res['end'] in (4, 7) or n < written
    try:
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', round(mhz * 1000000)))
        if gain: fcntl.ioctl(fd, TX_GAIN, struct.pack('<I', gain))
        start()
        for p in packets:
            p = memoryview(p)
            while p and running:
                try: n = os.write(fd, p); p = p[n:]; written += n // 4
                except BrokenPipeError:                                     # it ended by itself
                    stop()
                    if res['end'] in (4, 6, 7) and not res['errno']: start()
            if not running: break
        if running: stop()
    finally: os.close(fd)                                                   # (cuts a stream off that still runs)
    return res


def mt7921():
    """Is the card an MT7921? Its bus is slower"""
    import glob
    for d in glob.glob('/sys/bus/pci/drivers/mt7921e/*/device'):
        with open(d) as f: return f.read().strip() == '0x7961'
    return False


def top_rate(fast=None, slow=None):
    """The rate to send at. Without the overclock the driver takes 5.85 MS/s, but above 5.5 the card's stores have hardly any time to spare.
    SLOW, an MT7921: at most 3.95 MS/s, with the overclock 5.85; 16/3 MS/s is its cleanest"""
    if fast is None:
        try: fast = open('/sys/module/mt7921e/parameters/sdr_tx_fast').read().strip() == 'Y'
        except OSError: fast = False
    if mt7921() if slow is None else slow: return 5333334 if fast else 3950000
    return 7530000 if fast else 5500000


def ratio(rate, top):
    """The simplest up / down that brings RATE within 7 % below TOP (or the nearest there is); 1 if it is there already"""
    best = Fraction(1)
    for down in range(1, 21):
        r = Fraction(int(top * down / rate), down)
        if r > best: best = r
        if best * Fraction(rate) >= .93 * top: break
    return best


class Shaper:
    """int16 I, Q as bytes, piece by piece -> the same for the card: brought to RATE * up / down, level set.
    The filter also undoes the roll-off of samples that are held (sin x / x) at the new rate. DB <= 0."""
    def __init__(self, r, db=0):
        import numpy as np
        self.np = np; self.up, self.down = r.numerator, r.denominator; self.k = 10 ** (db / 20); self.clipped = 0; self.h = None; self.open = self.whole = False
        if r != 1:
            from scipy.signal import firwin2, upfirdn
            self.upfirdn = upfirdn; edge = 1 / self.up; n = 2 * 16 * self.up + 1          # in units of half the inner rate, RATE * up; 32 taps a phase
            f = np.linspace(0, .98 * edge, 60); g = 1 / np.sinc(f * self.down / 2)          # cut at half of RATE; the window makes it a slope from 0.42 to 0.58
            self.h = firwin2(n, np.r_[f, 1.02 * edge, 1], np.r_[g, 0, 0], nfreqs=max(2049, 1 + 2 ** int(np.ceil(np.log2(16 * n)))), window=('kaiser', 6.0)) * self.up
        self.reset()

    def reset(self): self.rest = self.np.zeros(0 if self.h is None else 16, complex); self.at = 0 if self.h is None else 16 * self.up; self.open = False

    def _out(self, x):
        np = self.np; x = x * self.k; y = np.round(np.stack([x.real, x.imag], 1)); self.clipped += int((abs(y) > 32767).any(1).sum())
        return np.clip(y, -32767, 32767).astype('<i2').tobytes()

    def __call__(self, data, last=False):
        """LAST: nothing follows, send what the filter still holds"""
        np = self.np; x = np.frombuffer(data, '<i2').astype(float); x = x[::2] + 1j * x[1::2]
        if self.h is None: return self._out(x)
        # self.rest: input still needed. self.at: the next output sample's place, in steps of RATE * up from self.rest[0]; its filter reaches 16 input samples either way
        x = np.r_[self.rest, x, np.zeros(16 if last else 0)]; self.open = not last; end = (len(x) - 16) * self.up          # outputs before END have all they need
        n = max(0, -(-(end - self.at) // self.down))
        if n:
            # upfirdn gives every DOWN-th sample of the full convolution from its start: shift the filter so that the first wanted one is among them
            first = self.at + (len(self.h) - 1) // 2; skip = first % self.down; pad = (self.down - skip) % self.down
            y = self.upfirdn(np.r_[np.zeros(pad), self.h], x, self.up, self.down)[(first + pad) // self.down:][:n]; self.at += n * self.down
        else: y = np.zeros(0, complex)
        drop = max(0, min(len(x), self.at // self.up - 16)); self.rest = x[drop:]; self.at -= drop * self.up
        if last: self.reset()
        return self._out(y)


def shaped(packets, shaper):
    """The packets through the shaper. Where there is None between them, a pause: what came since the last one goes out as one piece, with
    all the filter holds (long ones in several, right after each other)"""
    held = b''
    for p in packets:
        if p is None: held += shaper(b'', last=True) if shaper.open else b''
        else: held += shaper(p)
        while len(held) > (1 << 19 if shaper.whole else 0) or p is None and held: n = min(len(held), 1 << 18); yield held[:n]; held = held[n:]
    held += shaper(b'', last=True) if shaper.open else b''
    if held: yield held


def level(db):
    """dB -> (GAIN, dB left for the samples)"""
    if db > 9.5: raise ValueError('at most +9.5 dB')
    g = max(0, min(80, round(db / 9.5 * 80))); return g, min(0, db)


def stdin_packets(limit, pause=None):
    """What stdin has, in whole samples, until it ends or LIMIT bytes are through. None after PAUSE seconds without any."""
    rest = b''
    while limit > 0:
        if pause and not select.select([0], [], [], pause)[0]:
            yield None; select.select([0], [], [])
        if not (d := os.read(0, min(1 << 18, limit))): break
        limit -= len(d); d = rest + d; n = len(d) & ~3; rest = d[n:]
        if n: yield d[:n]


def main():
    a = argparse.ArgumentParser(usage=__doc__.replace('%', '%%'), add_help=False)
    a.add_argument('file'); a.add_argument('rate', type=float); a.add_argument('sec', type=float, nargs='?'); a.add_argument('gain', type=int, nargs='?', default=0); a.add_argument('mhz', type=int, nargs='?', default=5805)
    a.add_argument('--as-is', action='store_true'); a.add_argument('--packets', action='store_true'); a.add_argument('--db', type=float); o = a.parse_args()
    if o.rate < 10000: sys.exit(f'sdr_tx.py: RATE is in samples/s, at least 10000, not {o.rate:g}')
    try: gain, db = (o.gain, 0) if o.db is None else level(o.db); r = Fraction(1) if o.as_is else ratio(o.rate, top_rate())
    except ValueError as e: sys.exit(f'sdr_tx.py: {e}')
    rate = float(o.rate * r); shaper = None
    if o.db is not None and o.gain: a.error('GAIN or --db, not both')
    if r != 1 or db or o.packets: shaper = Shaper(r, db); shaper.whole = o.packets
    if len(os.sched_getaffinity(0)) == os.cpu_count(): os.sched_setaffinity(0, quiet_cpus())
    if o.file == '-' and o.sec is None: sys.exit(__doc__)
    sec = 8 if o.sec is None else o.sec; limit = int(o.rate * sec) * 4 if sec else 1 << 62
    if o.sec is None and os.path.getsize(o.file) > limit: print('the first 8 s of the file; for more give SECONDS', file=sys.stderr)
    if o.file != '-': os.dup2(os.open(o.file, os.O_RDONLY), 0)
    p = stdin_packets(limit, .002 if shaper and o.packets else None)
    try: s = stream(shaped(p, shaper) if shaper else p, rate, gain, mhz=o.mhz)
    except OSError as e: sys.exit(f'sdr_tx.py: {rate:.0f} samples/s at {o.mhz} MHz: {e.strerror}')
    print(f"{s['samples']} samples at {rate:.0f}/s, end {s['end']} ({END.get(s['end'])}), {s['cuts']} cuts, {s['gaps']} gaps, {s['late']} samples late, ring low {s['ring_low']}; "
          + (f'{shaper.clipped} clipped; ' if shaper and shaper.clipped else '') + (os.strerror(s['errno']) if s['errno'] else 'the PC was too slow' if o.file != '-' and s['gaps'] else 'ok'), flush=True)
    sys.exit(s['errno'] != 0 or s['end'] not in (1, 6) or s['cuts'] > 0 or o.file != '-' and s['gaps'] > 0)


if __name__ == '__main__': main()
