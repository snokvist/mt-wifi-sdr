"""Receive-only captures for one SDR session: NAME CHAIN RATE MHZ GAIN SECS. Prints the driver's counters for each."""
import fcntl, os, struct, sys, time
START, STOP, INFO, GAIN, TUNE, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40085305, 0x40045306
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); out = sys.argv[1]
def run(name, chain, rate, mhz, gain, secs):
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', chain))
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', *gain))
    t = time.monotonic(); fcntl.ioctl(fd, TUNE, struct.pack('<Q', int(mhz * 1e6))); t = time.monotonic() - t
    fcntl.ioctl(fd, START, struct.pack('<II', rate, round(mhz)))
    want = int(rate * 4e6 * (2 if chain == 2 else 1)); skip = want // 5; keep = int(want * secs); got = 0; buf = []
    t0 = time.monotonic()
    while got < skip + keep:
        b = os.read(fd, 4 << 20); got += len(b)
        if got > skip: buf.append(b)
    dt = time.monotonic() - t0
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    p, by, dr, sg, dg, bl, st, ra, fr, ch = struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, INFO, bytes(56)))
    open(f'{out}/{name}.bin', 'wb').write(b''.join(buf)[:keep])
    print(f'{name}: tune {t*1e3:.1f} ms, {got/dt/1e6:.1f} of {want/1e6:.0f} MB/s, drops {dr} seq {sg} dev {dg} len {bl}', flush=True)
M = (1, 4, 4, 12); A = (0, 0, 0, 0)
try:
    for c in (0, 1):
        for mhz in (2412, 2437, 2442, 2462, 5180, 5200, 5260, 5500, 5580, 5745, 5785): run(f'c{c}_40_{mhz}', c, 40, mhz, M, 0.45)
        for mhz in (2437, 5210, 5775): run(f'c{c}_80_{mhz}', c, 80, mhz, M, 0.3)
    run('c0_40_2437_agc', 0, 40, 2437, A, 0.45); run('c0_40_5180_agc', 0, 40, 5180, A, 0.45)
    run('c2_40_2437', 2, 40, 2437, M, 0.3); run('c2_40_5180', 2, 40, 5180, M, 0.3)
finally: os.close(fd)
