# mt-wifi-sdr evidence (FINDINGS "Where the blanking sits"). Chain 0, tap 4, 40 MS/s at 2437 MHz, manual gain
# LNA 4 / LPF 4 / digital +12. Flips one bit at a time in a PHY register range (default chain 0's CSD,
# 0x83000000..0x830003dc, minus the gain forces and the AGC table port), skips bits that read back unchanged,
# captures 0.3 s and prints zero runs (>= 8 words) per second, floor and busy share. A baseline per register.
# Every bit is put back after its test. usage: python3 -I blank_scan.py [FIRST LAST [CHAIN]]  (hex addresses;
# CHAIN 1 captures tap 5 instead, at 5190 MHz where chain 1 sees the AP best)
import fcntl, os, signal, struct, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../2026-12-18-dual'))
import lane_scan as L                                                     # noqa: E402
L.FREQ = 2437
SKIP = {0xc4, 0xd0, 0xdc, 0x108, 0x150}                 # gain forces (GAIN ioctl), AGC table port


def stats(w):
    if len(w) < 100000:
        return None
    z = np.concatenate(([0], (w == 0).astype(np.int8), [0]))
    d = np.diff(z)
    s, e = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    runs = np.count_nonzero(e - s >= 8) / (len(w) / 40e6)
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = i.astype(np.float64) ** 2 + q.astype(np.float64) ** 2
    p = p[:len(p) // 40 * 40].reshape(-1, 40).mean(1)
    fl = np.percentile(p, 10)
    return runs, 10 * np.log10(fl + 1e-3), np.mean(p > 10 * fl) * 100


def fmt(r):
    return 'STALL/short' if r is None else f'runs {r[0]:6.0f}/s floor {r[1]:5.1f} busy {r[2]:4.1f} %'


def main():
    signal.signal(signal.SIGALRM, L.on_alarm)
    a0, a1 = (int(sys.argv[1], 16), int(sys.argv[2], 16)) if len(sys.argv) > 2 else (0x83000000, 0x830003dc)
    ch = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    if ch:
        L.FREQ = 5190
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, 0x40045306, struct.pack('<I', ch))
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, L.FREQ)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    for a in range(a0, a1 + 4, 4):
        if a & 0xfff in SKIP:
            continue
        v0 = L.phy(a)
        base = stats(L.cap(fd))
        print(f'{a:08x} {v0:08x} base: {fmt(base)}', flush=True)
        for bit in range(32):
            m = 1 << bit
            try:
                L.phy(a, m, (v0 ^ m) & m)
                got = L.phy(a)
                if got == v0:
                    continue
                r = stats(L.cap(fd))
                flag = ''
                if r and base and r[0] < 0.3 * base[0]:
                    flag = '  <-- FEWER RUNS'
                elif r and base and r[0] > 2 * base[0] + 200:
                    flag = '  <-- more runs'
                print(f'{a:08x} bit {bit:2d} {v0:08x}->{got:08x}: {fmt(r)}{flag}', flush=True)
            finally:
                L.phy(a, m, v0 & m)
        if L.phy(a) != v0:
            print(f'{a:08x} NOT RESTORED: {L.phy(a):08x} (want {v0:08x})', flush=True)
    fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0))
    os.close(fd)


if __name__ == '__main__':
    main()
