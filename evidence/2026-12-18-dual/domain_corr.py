# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Even vs odd words of one capture: correlation
# in quiet 1 us blocks (adjacent samples of one chain: high; two receivers: ~0) and in strong blocks
# (two chains seeing the same frame: high, with a steady phase). Domain-1 tap 4 and tap 5 as references.
import fcntl, os, signal, struct, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
CAPS = os.path.abspath(__file__ + '/../../../captures/dual')
FREQ = L.FREQ = int(sys.argv[1]) if len(sys.argv) > 1 else 5180

def iq(w):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return (i + 1j * q).astype(np.complex128)

def corr(w, n=20):
    e, o = iq(w[0::2]), iq(w[1::2]); k = min(len(e), len(o)) // n * n
    e, o = e[:k].reshape(-1, n), o[:k].reshape(-1, n)
    e = e - e.mean(); o = o - o.mean()
    pe, po = (np.abs(e) ** 2).mean(1), (np.abs(o) ** 2).mean(1)
    c = (e * o.conj()).mean(1)
    fl = np.percentile(pe, 10)
    quiet, loud = pe < 2 * fl, pe > 100 * fl
    r = lambda s: np.abs(c[s].sum()) / np.sqrt(pe[s].sum() * po[s].sum()) if s.any() else float('nan')
    per = np.abs(c[loud]) / np.sqrt(pe[loud] * po[loud]) if loud.any() else np.array([np.nan])
    ph = np.angle(c[loud]) if loud.any() else np.array([np.nan])
    return r(quiet), np.median(per), loud.sum(), np.std(np.unwrap(ph)) if loud.sum() > 1 else float('nan')

def main():
    signal.signal(signal.SIGALRM, L.on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, L.START, struct.pack('<II', 40, FREQ)); fcntl.ioctl(fd, L.STOP)
    fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    m0, x0 = L.phy(0x830ad440), L.phy(0x830ad448)
    try:
        for name, mode, mux in (('d1 tap4', 0x13, 0x008c0400), ('d1 tap5', 0x13, 0x008c0500),
                                ('d0 sel 0c', 0x11, 0x002f000c), ('d0 sel 0e', 0x11, 0x002f000e),
                                ('d0 sel 04', 0x11, 0x002f0004), ('d0 sel 13', 0x11, 0x002f0013),
                                ('d0 sel 14', 0x11, 0x002f0014)):
            L.phy(0x830ad440, 0xff, mode); L.phy(0x830ad448, 0x0fffffff, mux)
            w = L.cap(fd, 1.0)
            if len(w) < 1000:
                print(name, 'STALL'); continue
            rq, rl, nl, sd = corr(w)
            print(f'{name}: quiet even/odd corr {rq:.3f}, loud median {rl:.3f} over {nl} blocks, '
                  f'phase spread {sd:.2f} rad', flush=True)
            np.save(f'{CAPS}/{name.replace(" ", "_")}.npy', w[:8000000])
    finally:
        L.phy(0x830ad440, 0xffffffff, m0); L.phy(0x830ad448, 0x0fffffff, x0); os.close(fd)

if __name__ == '__main__':
    main()
