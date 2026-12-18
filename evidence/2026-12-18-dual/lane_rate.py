# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Like lane_scan.py, at a chosen rate: writes each
# value of one byte of a capture-mux word and reports the floors by word position (mod 2/4/8).
# usage: python3 -I lane_rate.py RATE ADDR SHIFT [VALUES...]   (default values 0..31)
import fcntl, os, signal, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402

def floors(w, k):
    return L.floors(w, k)

def main():
    rate, addr, shift = int(sys.argv[1]), int(sys.argv[2], 16), int(sys.argv[3])
    vals = [int(v, 0) for v in sys.argv[4:]] or list(range(32))
    signal.signal(signal.SIGALRM, L.on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    def cap():
        fcntl.ioctl(fd, L.START, struct.pack('<II', rate, 5500))
        b = bytearray(); import time
        signal.setitimer(signal.ITIMER_REAL, 1.3)
        try:
            t0 = time.monotonic()
            while time.monotonic() - t0 < 0.3: b += os.read(fd, 4 << 20)
        except L.Stall: pass
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0); fcntl.ioctl(fd, L.STOP)
            signal.setitimer(signal.ITIMER_REAL, 1.0)
            try:
                while os.read(fd, 4 << 20): pass
            except L.Stall: pass
            signal.setitimer(signal.ITIMER_REAL, 0)
        return np.frombuffer(bytes(b[:len(b) // 32 * 32]), '<u4')
    fcntl.ioctl(fd, L.START, struct.pack('<II', rate, 5500)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    L.phy(0x83010108, 0x3f000000, (-12 & 0x3f) << 24)
    for tap in (4, 5):
        L.phy(0x830ad448, 0xf00, tap << 8); w = cap()
        print(f'rate {rate} baseline tap {tap}: {len(w)} words, mod8', ' '.join(f'{v:5.1f}' for v in floors(w, 8)), flush=True)
    L.phy(0x830ad448, 0xf00, 4 << 8)
    v0 = L.phy(addr)
    m = 0xff << shift
    try:
        for v in vals:
            L.phy(addr, m, v << shift); got = L.phy(addr); w = cap()
            if len(w) < 1000:
                print(f'{addr:08x}={got:08x}: STALL', flush=True); continue
            f8 = floors(w, 8)
            z = np.count_nonzero(w == 0) / len(w) * 100
            print(f'{addr:08x}={got:08x}: zero {z:4.1f} %, mod8 ' + ' '.join(f'{x:5.1f}' for x in f8) +
                  f', spread {max(f8) - min(f8):4.1f}', flush=True)
    finally:
        L.phy(addr, m, v0 & m); os.close(fd)

if __name__ == '__main__':
    main()
