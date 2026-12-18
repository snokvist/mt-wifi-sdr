# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). For live domain-0 SELs: floors of even and odd
# words with both chains at LNA 4, then chain 1's LNA at 0 (CSD +0xc4 copied from a GAIN 0,4,12 readback),
# then chain 0's. A word position that follows one chain's LNA carries that chain. --clk: instead stop one
# chain's PHY clocks (0x83080004/8 or 0x83090004/8 [13:11, 6]) and see which words go flat.
import fcntl, os, signal, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
CSD = lambda c, o: 0x83000000 + (c << 16) + o

def main():
    clk = '--clk' in sys.argv
    sels = [int(s, 16) for s in sys.argv[1:] if s != '--clk'] or [0x04, 0x06, 0x0c, 0x0e, 0x13, 0x14]
    signal.signal(signal.SIGALRM, L.on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, 5500)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 0, 4, 12)); lo = L.phy(CSD(0, 0xc4))
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12)); hi = L.phy(CSD(0, 0xc4))
    print(f'CSD +0xc4: LNA 4 {hi:08x}, LNA 0 {lo:08x}')
    m0, x0 = L.phy(0x830ad440), L.phy(0x830ad448)
    try:
        for sel in sels:
            if sel == 0x100:
                L.phy(0x830ad440, 0xffffffff, m0); L.phy(0x830ad448, 0x0fffffff, x0); name = 'domain1 tap4'
            else:
                L.phy(0x830ad440, 0xff, 0x11); L.phy(0x830ad448, 0x0fffffff, (1 << 21) | (0xf << 16) | sel)
                name = f'sel {sel:02x}'
            out = []
            cases = (('both', hi, hi), ('ch1 LNA0', hi, lo), ('ch0 LNA0', lo, hi)) if not clk else \
                (('both', None, None), ('ch1 clk off', 0x83090000, None), ('ch0 clk off', 0x83080000, None))
            for tag, c0, c1 in cases:
                if clk:
                    if c0:
                        L.phy(c0 + 4, 0x3840, 0); L.phy(c0 + 8, 0x3840, 0)
                else:
                    L.phy(CSD(0, 0xc4), 0xffffffff, c0); L.phy(CSD(1, 0xc4), 0xffffffff, c1)
                w = L.cap(fd, 0.3)
                if clk and c0:
                    L.phy(c0 + 4, 0x3840, 0x3840); L.phy(c0 + 8, 0x3840, 0x3840)
                if len(w) < 1000:
                    out.append(f'{tag} STALL'); continue
                f = L.floors(w, 2)
                u = [len(np.unique(w[j::2][:200000])) for j in (0, 1)]
                out.append(f'{tag} {f[0]:5.1f}/{f[1]:5.1f} ({u[0]}/{u[1]} values)')
            print(name + ': even/odd floors: ' + ', '.join(out), flush=True)
    finally:
        L.phy(CSD(0, 0xc4), 0xffffffff, hi); L.phy(CSD(1, 0xc4), 0xffffffff, hi)
        L.phy(0x830ad440, 0xffffffff, m0); L.phy(0x830ad448, 0x0fffffff, x0); os.close(fd)

if __name__ == '__main__':
    main()
