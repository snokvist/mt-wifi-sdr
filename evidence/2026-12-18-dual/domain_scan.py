# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). The MT7996's domain-0 capture (MODE 0x11, MUX
# ACT0 bit 21, SEL0 [7:0], RATE0 [17:16]) carries path 0 in the beat's low half and path 1 in the high
# half. Tries MODE x activation x SEL0 0..255 at 40 MS/s, chain 1 24 dB below chain 0; reports live ones.
# usage: python3 -I domain_scan.py   (restores 0x830ad440 / 0x830ad448 at the end)
import fcntl, os, signal, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402

def main():
    signal.signal(signal.SIGALRM, L.on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, 5500)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    L.phy(0x83010108, 0x3f000000, (-12 & 0x3f) << 24)
    m0, x0 = L.phy(0x830ad440), L.phy(0x830ad448)
    seen = {}
    try:
        for mode, act in ((0x11, 21), (0x13, 21), (0x11, 23), (0x14, 24), (0x21, 21), (0x31, 24)):
            L.phy(0x830ad440, 0xff, mode)
            for sel in range(256):
                L.phy(0x830ad448, 0x0fffffff, (1 << act) | (3 << 16) | (3 << 18) | sel)
                w = L.cap(fd, 0.15)
                if len(w) < 1000:
                    continue
                f4 = L.floors(w, 4)
                z = np.count_nonzero(w == 0) / len(w) * 100
                key = (round(f4[0]), round(f4[2]), round(z))
                tag = 'same as before' if key in seen else ''
                seen.setdefault(key, (mode, act, sel))
                print(f'mode {mode:02x} act {act} sel {sel:02x}: {len(w) / 0.15 / 1e6:5.1f} Mw/s, zero {z:5.1f} %, '
                      f'mod4 ' + ' '.join(f'{v:5.1f}' for v in f4) + f', spread {max(f4) - min(f4):4.1f} {tag}', flush=True)
    finally:
        L.phy(0x830ad440, ~0 & 0xffffffff, m0); L.phy(0x830ad448, 0x0fffffff, x0); os.close(fd)

if __name__ == '__main__':
    main()
