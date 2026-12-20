"""Gain steps from access points' beacons, receive only. Their power is constant and they come every 102.4 ms: the power is folded over
that and the median over the periods kept, which drops other traffic. Both chains at once, digital gain not in the path (dual tap).
Their level drifts by some dB within minutes, so every step is measured against its neighbour in turn, A B A B ... A, and only
differences next to each other in time count. A strong source for the low steps, weaker ones for the high LNA steps.
usage: gaincal.py STRONG_MHZ WEAK_MHZ..."""
import fcntl, os, struct, sys, time, numpy as np
START, STOP, GAIN, TUNE, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40085305, 0x40045306
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); B = 160; PER = 102400 // 4; NP = 5          # blocks of 4 us at 40 MS/s
def grab(g):
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, *g, 0)); fcntl.ioctl(fd, START, struct.pack('<II', 40, F))
    need = (PER * NP * B + 2_000_000) * 8; buf = bytearray()
    while len(buf) < need: buf += os.read(fd, 4 << 20)
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    return np.frombuffer(buf, '<u4')[4_000_000:][:PER * NP * B * 2]
def level(w):
    """Per chain: beacon power over the floor in dB, the floor, how much of full scale the beacon reaches"""
    out = []
    for k in (0, 1):
        p = np.empty(PER * NP, np.float32); m = np.empty(PER * NP, np.int16); x = w[k::2].reshape(-1, B)
        for i in range(0, len(x), 8192):
            y = x[i:i + 8192]; a = ((((y >> 16) & 0x3fff) ^ 0x2000).astype(np.int16) - 0x2000); b = (((y & 0x3fff) ^ 0x2000).astype(np.int16) - 0x2000)
            p[i:i + 8192] = (a.astype(np.float32) ** 2 + b.astype(np.float32) ** 2).mean(1); m[i:i + 8192] = np.maximum(np.abs(a).max(1), np.abs(b).max(1))
        f = np.median(p.reshape(NP, PER), 0); pk = np.median(m.reshape(NP, PER), 0); n = np.percentile(f, 20)
        c = np.convolve(np.concatenate((f, f[:24])), np.ones(25) / 25, 'valid'); s = int(c.argmax()); ix = (np.arange(s + 3, s + 22)) % PER      # 100 us of the strongest beacon
        out.append((10 * np.log10(max(np.median(f[ix]) - n, 1e-3)), 10 * np.log10(n), pk[ix].max()))
    return out
N = 10
def contrast(F, a, b):
    """gain(b) - gain(a) on both chains"""
    r = [level(grab(b if i % 2 else a)) for i in range(2 * N + 1)]
    for k in (0, 1):
        d = []
        for i in range(1, 2 * N, 2):
            t = [r[j][k] for j in (i - 1, i, i + 1)]
            if all(x[2] < 7000 and x[0] - x[1] > 6 for x in t): d.append(t[1][0] - (t[0][0] + t[2][0]) / 2)
        lv = np.median([r[j][k][0] for j in range(0, 2 * N + 1, 2)]); fl = np.median([r[j][k][1] for j in range(0, 2 * N + 1, 2)])
        if len(d) < 5: print(f'{F} chain {k} {a[0]}/{a[1]} -> {b[0]}/{b[1]}: only {len(d)} usable (level {lv:.0f}, floor {fl:.0f} dB)', flush=True); continue
        q = np.percentile(d, (25, 50, 75)); print(f'{F} chain {k} {a[0]}/{a[1]} -> {b[0]}/{b[1]}: {q[1]:+.1f} dB, half of them within {q[2]-q[0]:.1f}, n {len(d)} (level {lv:.0f}, floor {fl:.0f} dB)', flush=True)
try:
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2))
    for i, F in enumerate(map(int, sys.argv[1:])):
        fcntl.ioctl(fd, TUNE, struct.pack('<Q', F * 10**6))
        for a, b in ([((l, 0), (l + 1, 0)) for l in range(3)] + [((0, 0), (0, p)) for p in range(1, 10)] if i == 0 else [((l, 4), (l + 1, 4)) for l in range(1, 5)]): contrast(F, a, b)
finally: os.close(fd)
