# mt-wifi-sdr evidence (FINDINGS "Two chains at once"); needs SDR mode and /sys/kernel/debug/mt7921_sdr.
# Run with python3 -I. Chain 0 digital gain +12, chain 1 -12 (24 dB apart), tap 4. Flips one bit at a time
# in the capture mux words (0x830ad43c..0x830ad46c), captures 0.3 s at 40 MS/s, 5500 MHz, and reports the
# noise floor at each word position mod 2 and mod 4: a stream carrying both chains shows positions about
# 24 dB apart. A capture that delivers nothing is a stall (alarm). Every bit is put back after its test.
import fcntl, os, signal, struct, sys, time
import numpy as np
START, STOP, GAIN = 0x40085301, 0x5302, 0x40105304
P = '/sys/kernel/debug/mt7921_sdr/phy'
REGS = [0x830ad43c, 0x830ad440, 0x830ad448, 0x830ad460, 0x830ad464, 0x830ad468, 0x830ad46c]
FREQ = 5500                                    # cap() starts (and so tunes) here
SKIP = {0x830ad448: 0x000c0f00}                 # tap and divider: known


def phy(a, c=0, s=0):
    open(P, 'w').write(f'{a:x} {c:x} {s:x}')
    return int(open(P).read().split()[1], 16)


class Stall(Exception):
    pass


def on_alarm(*_):
    raise Stall()


def cap(fd, secs=0.3):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, FREQ))
    b = bytearray()
    signal.setitimer(signal.ITIMER_REAL, secs + 1.0)
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < secs:
            b += os.read(fd, 4 << 20)
    except Stall:
        pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        fcntl.ioctl(fd, STOP)
        signal.setitimer(signal.ITIMER_REAL, 1.0)
        try:
            while os.read(fd, 4 << 20):
                pass
        except Stall:
            pass
        signal.setitimer(signal.ITIMER_REAL, 0)
    return np.frombuffer(bytes(b[:len(b) // 16 * 16]), '<u4')


def floors(w, k):
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (i.astype(np.float64) ** 2 + q.astype(np.float64) ** 2)
    out = []
    for j in range(k):
        x = p[j::k]
        x = x[:len(x) // 40 * 40].reshape(-1, 40).mean(1)
        out.append(10 * np.log10(np.percentile(x, 10) + 1e-3))
    return out


def line(tag, w):
    if len(w) < 1000:
        return f'{tag}: STALL ({len(w)} words)'
    f2, f4 = floors(w, 2), floors(w, 4)
    z = np.count_nonzero(w == 0) / len(w) * 100
    hi = np.count_nonzero(w & 0xc000c000) / len(w) * 100
    return (f'{tag}: {len(w) / 0.3 / 1e6:5.1f} Mw/s, zero {z:4.1f} %, bits31:30/15:14 set {hi:4.1f} %, '
            f'floor mod2 {f2[0]:5.1f} {f2[1]:5.1f}, mod4 ' + ' '.join(f'{v:5.1f}' for v in f4) +
            f', spread {max(f4) - min(f4):4.1f}')


def main():
    signal.signal(signal.SIGALRM, on_alarm)
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, START, struct.pack('<II', 40, 5500))
    fcntl.ioctl(fd, STOP)
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    phy(0x83010108, 0x3f000000, (-12 & 0x3f) << 24)      # chain 1 digital -12
    print(line('baseline tap 4', cap(fd)), flush=True)
    phy(0x830ad448, 0xf00, 5 << 8)
    print(line('baseline tap 5', cap(fd)), flush=True)
    phy(0x830ad448, 0xf00, 4 << 8)
    regs = [int(a, 16) for a in sys.argv[1:]] or REGS
    for a in regs:
        v0 = phy(a)
        for bit in range(32):
            m = 1 << bit
            if SKIP.get(a, 0) & m:
                continue
            phy(a, m, (v0 ^ m) & m)
            got = phy(a)
            print(line(f'{a:08x} bit {bit:2d} {v0:08x}->{got:08x}', cap(fd)), flush=True)
            phy(a, m, v0 & m)
    os.close(fd)


if __name__ == '__main__':
    main()
