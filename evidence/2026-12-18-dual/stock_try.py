# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Domain-0 SEL 0x13 at 2437 MHz: path 0 = chain 0,
# path 1 (odd words) zero. Applies each stock PHY word that differs (phy_diff_2437.txt) alone, then all
# of them, and reports the odd words. Every word is put back.
import fcntl, os, signal, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
L.FREQ = 2437
SEL = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x13
KEEP = {0x830ad440, 0x830ad448, 0x830a1000, 0x830a1004, 0x830a1008, 0x830a3008}   # capture set-up

def odd(w):
    if len(w) < 1000:
        return 'STALL'
    f = L.floors(w, 2)
    z = np.count_nonzero(w[1::2] == 0) / len(w[1::2]) * 100
    return f'even {f[0]:5.1f} odd {f[1]:5.1f} dB, odd zero {z:5.1f} %'

def main():
    diff = [(int(a, 16), int(s, 16), int(v, 16)) for a, _, s, _, v in (l.split() for l in open(sys.argv[1]))]
    diff = [d for d in diff if d[0] not in KEEP]
    signal.signal(signal.SIGALRM, L.on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, 2437)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    m0, x0 = L.phy(0x830ad440), L.phy(0x830ad448)
    L.phy(0x830ad440, 0xff, 0x11); L.phy(0x830ad448, 0x0fffffff, 0x002f0000 | SEL)
    now = {a: L.phy(a) for a, _, _ in diff}
    try:
        print('baseline:', odd(L.cap(fd, 0.2)), flush=True)
        for a, s, _ in (diff if '--each' in sys.argv else []):
            L.phy(a, 0xffffffff, s)
            r = odd(L.cap(fd, 0.2))
            L.phy(a, 0xffffffff, now[a])
            print(f'{a:08x} {now[a]:08x}->{s:08x}: {r}', flush=True)
        for a, s, _ in diff:
            L.phy(a, 0xffffffff, s)
        print('all stock:', odd(L.cap(fd, 0.2)), flush=True)
    finally:
        for a, _, _ in reversed(diff):
            L.phy(a, 0xffffffff, now[a])
        L.phy(0x830ad440, 0xffffffff, m0); L.phy(0x830ad448, 0x0fffffff, x0); os.close(fd)

if __name__ == '__main__':
    main()
