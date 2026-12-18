# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Domain-0 SEL 0x0e: RATE0 [17:16] x divider [19:18],
# START at 40 or 80 MS/s; words per second, both halves' floors, and saves 0.5 s for spectra.
import fcntl, os, signal, struct, sys, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
FREQ = 2437
B = 0x830ad400
signal.signal(signal.SIGALRM, L.on_alarm)
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
def cap(rate, secs=0.5):
    fcntl.ioctl(fd, L.START, struct.pack('<II', rate, FREQ)); b = bytearray()
    signal.setitimer(signal.ITIMER_REAL, secs + 1)
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs: b += os.read(fd, 4 << 20)
    except L.Stall: pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0); fcntl.ioctl(fd, L.STOP)
        signal.setitimer(signal.ITIMER_REAL, 1)
        try:
            while os.read(fd, 4 << 20): pass
        except L.Stall: pass
        signal.setitimer(signal.ITIMER_REAL, 0)
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4'), time.monotonic() - t0
fcntl.ioctl(fd, L.START, struct.pack('<II', 40, FREQ)); fcntl.ioctl(fd, L.STOP)
fcntl.ioctl(fd, L.GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
keep = {o: L.phy(B + o) for o in (0x40, 0x48)}
try:
    for rate in (40, 80):
        for r0 in (3, 2, 1):
            L.phy(B + 0x40, 0xff, 0x11)
            # START rewrites the divider [19:18] for its rate; RATE0 [17:16] is ours
            L.phy(B + 0x48, 0x0fffffff, 0x00200000 | r0 << 16 | 0x0e)
            w, dt = cap(rate)
            got = L.phy(B + 0x48)
            if len(w) < 1000:
                print(f'START {rate}, RATE0 {r0}: mux {got:08x} STALL', flush=True); continue
            f = L.floors(w, 2)
            print(f'START {rate}, RATE0 {r0}: mux {got:08x}, {len(w) / 0.5 / 1e6:5.1f} Mw/s, even/odd floor {f[0]:5.1f}/{f[1]:5.1f}', flush=True)
            np.save(f'/home/snokvist/mt-wifi-sdr/captures/dual/sel0e_{rate}_{r0}.npy', w[:16000000])
    for rate in (40, 80):
        L.phy(B + 0x40, 0xffffffff, keep[0x40]); L.phy(B + 0x48, 0x0fffffff, keep[0x48])
        w, dt = cap(rate)
        np.save(f'/home/snokvist/mt-wifi-sdr/captures/dual/tap4_{rate}.npy', w[:16000000])
        print(f'tap4 START {rate}: {len(w) / 0.5 / 1e6:5.1f} Mw/s', flush=True)
finally:
    for o, v in keep.items():
        L.phy(B + o, 0xffffffff, v)
    os.close(fd)
