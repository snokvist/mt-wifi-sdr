# mt-wifi-sdr evidence: ways to freeze the gain updates, then the first GAIN and streams as a program does them: zero runs, digital gain in force, dip. Receive only.   sudo python3 -I dclast.py OUT.json
# The digital gain in force = noise on the single tap minus noise on the dual tap (before the digital gain).
import fcntl, json, mmap, os, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4')
N = 8192; WIN = np.hanning(N); af = np.abs(np.fft.fftfreq(N) * 160);
SKIP = {0xc4, 0xd0, 0xdc, 0x108, 0x150}                 # gain forces (GAIN ioctl), AGC table port
class Stall(Exception): pass
def alarm(*_): raise Stall()
signal.signal(signal.SIGALRM, alarm)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def stop():
    try: fcntl.ioctl(fd, 0x5302)
    except OSError: pass
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def chain(c): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c))
def gain(l, p, d=0, man=1): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', man, l, p, d))
def tune(m): fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', m * 1000000))
def dip(rate, mhz, c, spectra=32, skip=.015):                         # dB at 0.05 0.2 0.5 1 MHz off centre against 3-5 MHz, and that side level; None: no samples
    signal.setitimer(signal.ITIMER_REAL, 4)
    try:
        chain(c); af = np.abs(np.fft.fftfreq(N) * rate); BAND = [(af >= x - w) & (af <= x + w) for x, w in ((.05, .03), (.2, .05), (.5, .1), (1, .2))]; SIDE = (af >= 3) & (af <= 5)
        fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, mhz)); t0 = time.monotonic(); P = []; acc = []; have = 0; last = None
        while len(P) < spectra:
            n = os.readv(fd, [buf]) // 8192 * 2048; k = struct.unpack('I', fcntl.ioctl(fd, 0x80045308, bytes(4)))[0]
            if k != last: acc = []; have = 0; last = k
            if time.monotonic() - t0 < skip: acc = []; have = 0; continue
            acc.append(A[:n].copy()); have += n
            if have >= N:
                x = np.concatenate(acc); m = len(x) // N; P += list(np.abs(np.fft.fft(cx(x[:m * N]).reshape(m, N) * WIN, axis=1)) ** 2); acc = [x[m * N:]]; have = len(acc[0])
        signal.setitimer(signal.ITIMER_REAL, 0); p = np.median(P, 0); side = np.median(p[SIDE]); return [round(float(10 * np.log10(np.mean(p[b]) / side)), 1) for b in BAND] + [round(float(10 * np.log10(side)), 1)]
    except (Stall, OSError) as e:
        signal.setitimer(signal.ITIMER_REAL, 0); print('   no samples:', repr(e), flush=True); return None
    finally: stop()
def cap(c, mhz, blocks=3000):           # {chain: (5 %, 50 %, 99.9 %)} in dBFS
    chain(c); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, mhz)); n = 0; W = []
    while n < 600: n += os.readv(fd, [buf]) // 8192     # 30 ms to settle
    n = 0
    while n < blocks: k = os.readv(fd, [buf]) // 8192; W.append(A[:k * 2048].copy()); n += k
    fcntl.ioctl(fd, 0x5302); w = np.concatenate(W); out = {}
    for j in ((0, 1) if c == 2 else (c,)):
        z = cx(w[j::2] if c == 2 else w); z = z[:len(z) // 2048 * 2048].reshape(-1, 2048); z = z - z.mean(1, keepdims=True)
        out[j] = [round(float(x), 2) for x in np.percentile(10 * np.log10((np.abs(z) ** 2).mean(1) / 8192 ** 2 / 2 + 1e-12), (5, 50, 99.9))]
    return out

def profile(m, t=5):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0; P = [0] * (2 * t)
    while n < 19531 * t:
        k = os.readv(fd, [buf]) // 8192; w = A[:k * 2048]; e = np.flatnonzero(np.diff(np.concatenate(([0], (w == 0).view('i1'), [0])))); P[min(2 * t - 1, n * 2 // 19531)] += int(((e[1::2] - e[::2]) >= 8).sum()); n += k
    fcntl.ioctl(fd, 0x5302); return P

import itertools, random
G = 0x83000124; F = 0x0f000000; R = []
def st(): return [op(0x83000000 + (c << 16) + 0x3ec) >> 28 & 7 for c in (0, 1)]
def force(a, b, d, v):
    for c in (0x83000000, 0x83010000): op(c + 0x108, 0x3f000000, v << 24); op(c + 0x150, 0x80000000, d << 31); op(c + 0xc4, 3, a | b << 1)
def at(m, blocks=100):
    chain(0); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, m)); n = 0
    while n < blocks: n += os.readv(fd, [buf]) // 8192
    stop()
def freeze(t=.02): op(G, F, F); time.sleep(t); op(G, F, 0); time.sleep(.1)
def digital(m): L = {c: cap(c, m, 300) for c in (0, 1, 2)}; return [round(L[c][c][0] - L[2][c][0], 1) for c in (0, 1)]
def dips(): return [(dip(160, 6130, c, 16) or [0] * 5)[2] for c in (0, 1)]

def zero(lv=0):                                         # gain registers forced to LNA 0, LPF 0, digital 0, without the A-die clamp
    for c in (0x83000000, 0x83010000): op(c + 0x108, 0x3f000000, 0); op(c + 0x150, 0x8070f000, 0x80000000); op(c + 0xc4, 0x00f7f703, 3)
def agc():
    for _ in range(10):
        at(6130); freeze(); at(2437)
        time.sleep(.1)
        if st()[0] == 4: break
def forced6(): zero(); at(6130); freeze(); at(2437); time.sleep(.1)
def forced2(): zero(); at(2437); freeze()
W = {'AGC, 6130 then 2437': agc, 'forced 0/0/0, 6130 then 2437': forced6, 'forced 0/0/0, 2437': forced2, 'as today (AGC, 2437)': lambda: (at(2437), freeze())}
C = list(W) * 10; random.shuffle(C)
for w in C:
    gain(0, 0, 0, 0); at(2437); freeze(); W[w](); s = st(); gain(3, 0); chain(0); z = [profile(5500, 1), profile(2437, 1)]; chain(1); z.append(profile(5250, 1)); g = digital(6130); gain(4, 7); d = dips(); chain(0); z.append(profile(5500, 1)); R.append((w, s, z, g, d, dips(), st()))
for w in W:
    v = [r for r in R if r[0] == w]; print(f'  {w}:  starts with zero runs {sum(sum(map(sum, r[2])) > 0 for r in v)} of {len(v)}, runs {[sum(map(sum, r[2])) for r in v]}\n     old digital gain kept (chain 0, 1) {sum(abs(r[3][0]) > 3 for r in v)},{sum(abs(r[3][1]) > 3 for r in v)}   steps {[r[1] for r in v]}\n     dip at 0.5 MHz chain 0 {[r[4][0] for r in v]}  chain 1 {[r[4][1] for r in v]}   moved by 2 dB or more 1 s later: {sum(abs(a - b) >= 2 for r in v for a, b in zip(r[4], r[5]))}', flush=True)
gain(0, 0, 0, 0); json.dump(R, open(sys.argv[1], 'w'))
