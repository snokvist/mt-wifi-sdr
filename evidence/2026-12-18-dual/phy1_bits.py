# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Domain-0 SEL 0x13 at 2437 MHz: every value of
# +0x450 [3:0] and every bit of +0x454 [23:0] (the only writable bits there); does path 1 fill?
import fcntl, os, signal, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
from stock_try import odd                                                 # noqa: E402
L.FREQ = 2437
B = 0x830ad400
signal.signal(signal.SIGALRM, L.on_alarm)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, L.START, struct.pack('<II', 40, 2437)); fcntl.ioctl(fd, L.STOP)
fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
keep = {o: L.phy(B + o) for o in (0x40, 0x48, 0x50, 0x54)}
sel = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x13
try:
    L.phy(B + 0x40, 0xff, 0x11); L.phy(B + 0x48, 0x0fffffff, 0x002f0000 | sel)
    for v in range(16):
        L.phy(B + 0x50, 0xf, v); print(f'+0x450 = {v:x}:', odd(L.cap(fd, 0.2)), flush=True)
    L.phy(B + 0x50, 0xf, 0)
    for b in range(24):
        L.phy(B + 0x54, 0xffffff, 1 << b); print(f'+0x454 = {1 << b:06x}:', odd(L.cap(fd, 0.2)), flush=True)
finally:
    for o, v in keep.items():
        L.phy(B + o, 0xffffffff, v)
    os.close(fd)
