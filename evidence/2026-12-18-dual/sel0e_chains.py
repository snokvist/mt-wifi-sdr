# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Domain-0 SEL 0x0e vs domain-1 taps 4/5 at 2437 MHz:
# even/odd floors under GAIN (both chains) LNA 4 / LNA 0, and with one chain's +0xc4 put back to LNA 4.
import fcntl, os, signal, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
L.FREQ = int(sys.argv[1]) if len(sys.argv) > 1 else 2437
B = 0x830ad400
CSD = lambda c, o: 0x83000000 + (c << 16) + o
signal.signal(signal.SIGALRM, L.on_alarm)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, L.START, struct.pack('<II', 40, L.FREQ)); fcntl.ioctl(fd, L.STOP)
keep = {o: L.phy(B + o) for o in (0x40, 0x48)}
def gain(lna, only=None):
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, lna, 4, 12))
    if only is not None:                       # put the other chain back to LNA 4
        fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12)); hi = L.phy(CSD(0, 0xc4))
        fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, lna, 4, 12))
        L.phy(CSD(1 - only, 0xc4), 0xffffffff, hi)
try:
    for name, mode, mux in (('d1 tap4', 0x13, 0x008c0400), ('d1 tap5', 0x13, 0x008c0500), ('d0 sel 0e', 0x11, 0x002f000e)):
        L.phy(B + 0x40, 0xff, mode); L.phy(B + 0x48, 0x0fffffff, mux)
        out = []
        for tag, lna, only in (('LNA4', 4, None), ('LNA0 both', 0, None), ('LNA0 ch0', 0, 0), ('LNA0 ch1', 0, 1)):
            gain(lna, only)
            f = L.floors(L.cap(fd, 0.3), 2)
            out.append(f'{tag} {f[0]:5.1f}/{f[1]:5.1f}')
        print(f'{name}: ' + ', '.join(out), flush=True)
finally:
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    for o, v in keep.items():
        L.phy(B + o, 0xffffffff, v)
    os.close(fd)
