#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Transmit I/Q samples with the MT7922 (chain 0; owner-approved tests only). SDR mode must be up with SDR_TX=1.

usage: sdr_tx.py FILE.cs16 RATE [SECONDS [GAIN [MHZ]]]  one burst of at most 8 s from a file
       ... | sdr_tx.py - RATE SECONDS [GAIN [MHZ]]      a stream from stdin: continuous if the samples keep coming, silence while
                                                        there are none. SECONDS of samples at most; 0: until stdin ends
Samples: interleaved little-endian int16 I, Q; GAIN: 0 (default) to 80, 0.12 dB each; MHZ: 2422, 2437, 2452, 5745, 5765, 5785, 5805 (default) or 5825
RATE: 50000 to 5850000 samples/s, a stream up to 7530000 if SDR mode is up with SDR_TX_FAST=1 as well (the
chip's bus overclocked while transmitting)
Runs on CPUs without busy interrupts at its start, unless taskset has chosen some.
"""
import ctypes, fcntl, mmap, os, struct, sys, time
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
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', mhz * 1000000))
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
    fd = os.open(dev, os.O_RDWR); res = dict(samples=0, end=0, gaps=0, late=0, ring_low=24576, cuts=0, errno=0); running = False; written = 0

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
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', mhz * 1000000))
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


def stdin_packets(limit):
    """What stdin has, in whole samples, until it ends or LIMIT bytes are through."""
    rest = b''
    while limit > 0 and (d := os.read(0, min(1 << 18, limit))):
        limit -= len(d); d = rest + d; n = len(d) & ~3; rest = d[n:]
        if n: yield d[:n]


if __name__ == '__main__':
    rate = float(sys.argv[2]); sec = float(sys.argv[3]) if len(sys.argv) > 3 else None; gain = int(sys.argv[4]) if len(sys.argv) > 4 else 0; mhz = int(sys.argv[5]) if len(sys.argv) > 5 else 5805
    if len(os.sched_getaffinity(0)) == os.cpu_count(): os.sched_setaffinity(0, quiet_cpus())
    if sys.argv[1] == '-':
        if sec is None: sys.exit(__doc__)
        r = stream(stdin_packets(int(rate * sec) * 4 if sec else 1 << 62), rate, gain, mhz=mhz)
        print(f"{r['samples']} samples, end {r['end']} ({END.get(r['end'])}), {r['cuts']} cuts, {r['gaps']} gaps, {r['late']} samples late, ring low {r['ring_low']}; "
              f"{os.strerror(r['errno']) if r['errno'] else 'ok'}", flush=True)
        sys.exit(r['errno'] != 0 or r['end'] not in (1, 6) or r['cuts'] > 0)
    data = open(sys.argv[1], 'rb').read(-1 if sec is None else int(rate * sec) * 4)
    print(f'{time.time():.3f} play start', flush=True); r = burst(data, rate, gain, mhz=mhz)
    print(f"{time.time():.3f} play x: {r['played']} of {len(data) // 4} samples in {r['us']} us, end {r['end']} ({END.get(r['end'])}, no counter), {r['late']} samples late; "
          f"wall; feeder: low {r['ring_low']} words; restarts {r['restarts']}; {os.strerror(r['errno']) if r['errno'] else 'restored'}", flush=True)
    sys.exit(r['errno'] != 0 or r['end'] != 1)
