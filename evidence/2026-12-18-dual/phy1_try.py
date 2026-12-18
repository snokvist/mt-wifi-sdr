# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Domain-0 SEL 0x13 (chain 0) at 2437 MHz, then the
# MT7996's "PHY1" copy of the mode/mux words (+0x450 / +0x458) set for chain 1 (SEL 0x14): does the odd
# (path 1) slot fill? Also reports which bits of +0x450..+0x45c are writable.
import fcntl, os, signal, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
from stock_try import odd                                                 # noqa: E402
L.FREQ = 2437
B = 0x830ad400

def main():
    signal.signal(signal.SIGALRM, L.on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, 2437)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    keep = {o: L.phy(B + o) for o in (0x40, 0x48, 0x50, 0x54, 0x58, 0x5c)}
    try:
        for o in (0x50, 0x54, 0x58, 0x5c):
            L.phy(B + o, 0xffffffff, 0xffffffff); hi = L.phy(B + o)
            L.phy(B + o, 0xffffffff, 0); lo = L.phy(B + o)
            L.phy(B + o, 0xffffffff, keep[o])
            print(f'+0x{o:x}: was {keep[o]:08x}, writable {hi & ~lo:08x}')
        L.phy(B + 0x40, 0xff, 0x11); L.phy(B + 0x48, 0x0fffffff, 0x002f0013)
        print('sel 13 alone:', odd(L.cap(fd, 0.2)), flush=True)
        for mode in (0x11, 0x13, 0x14):
            for mux in (0x002f0014, 0x002f0013, 0x018f0500, 0x008f0500, 0x002f0005, 0x002f0018):
                L.phy(B + 0x50, 0xffffffff, 0x80000000 | mode); L.phy(B + 0x58, 0xffffffff, mux)
                print(f'PHY1 mode {mode:02x} mux {mux:08x}:', odd(L.cap(fd, 0.2)), flush=True)
    finally:
        for o, v in keep.items():
            L.phy(B + o, 0xffffffff, v)
        os.close(fd)

if __name__ == '__main__':
    main()
