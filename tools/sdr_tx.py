#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Send one transmit burst (MT7921_SDR_TX: 5805 MHz, chain 0, at most 8 s; owner-approved tests only).
SDR mode must be up with SDR_TX=1.

usage: sdr_tx.py FILE.cs16 RATE [SECONDS [GAIN]]        FILE: interleaved little-endian int16 I, Q; GAIN: 0 (default) to 80, 0.12 dB each
"""
import ctypes, fcntl, mmap, os, struct, sys, time
TUNE, TX, TX_GAIN, FMT = 0x40085305, 0xc0285307, 0x40045309, '<Q8I'          # struct mt7921_sdr_tx
END = {0: 'not started', 1: 'all played', 2: 'stopped', 3: 'time limit', 4: 'fed too slowly', 5: 'no cycle counter'}


def burst(data, rate, gain=0, dev='/dev/mt7921_sdr'):
    """data: int16 I, Q as bytes. Returns the result fields and the errno (0: fine).
    Python repeats an interrupted ioctl: a signal handler that returns makes the burst start again."""
    b = (ctypes.c_char * len(data)).from_buffer_copy(data)
    fd = os.open(dev, os.O_RDWR)
    try:
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5805000000))
        if gain: fcntl.ioctl(fd, TX_GAIN, struct.pack('<I', gain))         # (0 after every open)
        a = bytearray(struct.pack(FMT, ctypes.addressof(b), len(data) // 4, int(rate), 0, 0, 0, 0, 0, 0)); err = 0
        try: fcntl.ioctl(fd, TX, a, True)
        except OSError as e: err = e.errno
    finally: os.close(fd)
    return dict(zip(('played', 'us', 'end', 'late', 'ring_low', 'restarts'), struct.unpack(FMT, a)[3:]), errno=err)


if __name__ == '__main__':
    rate = float(sys.argv[2]); data = open(sys.argv[1], 'rb').read(int(rate * float(sys.argv[3])) * 4 if len(sys.argv) > 3 else -1)
    print(f'{time.time():.3f} play start', flush=True); r = burst(data, rate, int(sys.argv[4]) if len(sys.argv) > 4 else 0)
    print(f"{time.time():.3f} play x: {r['played']} of {len(data) // 4} samples in {r['us']} us, end {r['end']} ({END.get(r['end'])}, no counter), {r['late']} samples late; "
          f"wall; feeder: low {r['ring_low']} words; restarts {r['restarts']}; {os.strerror(r['errno']) if r['errno'] else 'restored'}", flush=True)
    sys.exit(r['errno'] != 0 or r['end'] != 1)
