# mt-wifi-sdr evidence (FINDINGS.md "Author's 2.4 GHz tables vs ours"); needs SDR mode and
# /sys/kernel/debug/mt7921_sdr. Usage: python3 -I tables_ab.py AUTHOR_HEADER [ROUNDS]
# AUTHOR_HEADER = git show ae3e810:driver/sdr_stock_2g.h. At 2437 MHz, alternates the A-die state between
# ours (as tuned) and the author's (band table + channel 6 column, the same registers the author's tune
# skips left out), 3 s captures each, and reports the same numbers for every capture.
import fcntl, os, re, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../tools'))
from bench_compare import report                                   # noqa: E402
START, STOP, GAIN, TUNE = 0x40085301, 0x5302, 0x40105304, 0x40085305
D = '/sys/kernel/debug/mt7921_sdr/rf'
COMPUTED = {(1, 0x184), (1, 0xc28), (1, 0xc68), (1, 0xc6c)}


def rf(port, reg, val=None):
    open(D, 'w').write(f'{port:x} {reg:x}' + ('' if val is None else f' {val:x}'))
    return int(open(D).read().split()[1], 16)


def author(path):
    t = open(path).read()
    band, ch = t.split('sdr_stock_ch[]')
    regs = {(int(p), int(a, 16)): int(v, 16)
            for p, a, v in re.findall(r'\{ ([01]), (0x[0-9a-f]+), (0x[0-9a-f]+) \}', band)}
    for p, a, vals in re.findall(r'\{ ([01]), (0x[0-9a-f]+), \{([^}]*)\} \}', ch):
        a = int(a, 16)
        if (0x258 <= a <= 0x268) or a == 0xdac:
            continue
        regs[(int(p), a)] = int(vals.split(',')[5], 16)            # channel 6 = 2437 MHz
    return {k: v for k, v in regs.items() if k not in COMPUTED}


def cap(fd, tab, keys, secs=3.0):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, 2437))        # START retunes: apply the state after it
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    for k in keys:
        rf(*k, tab[k])
    t0 = time.monotonic(); b = bytearray()
    while time.monotonic() - t0 < 0.2 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2:
            b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20):
        pass
    w = np.frombuffer(bytes(b), '<u4')
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex64) / 8192, int(np.count_nonzero(w == 0))


def main():
    theirs = author(sys.argv[1])
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, START, struct.pack('<II', 40, 2437))
    fcntl.ioctl(fd, TUNE, struct.pack('<Q', 2437000000))
    fcntl.ioctl(fd, STOP)
    ours = {k: rf(*k) for k in theirs}
    diff = [k for k in theirs if theirs[k] != ours[k]]
    print(f'{len(theirs)} registers, {len(diff)} differ from ours at 2437 MHz')
    try:
        for r in range(rounds):
            for name, tab in (('ours  ', ours), ('author', theirs)):
                x, z = cap(fd, tab, diff)
                report(f'round {r} {name}', x, z, 40e6)
    finally:
        for k in diff:
            rf(*k, ours[k])
        os.close(fd)


if __name__ == '__main__':
    main()
