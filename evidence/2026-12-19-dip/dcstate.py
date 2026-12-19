# mt-wifi-sdr evidence: does the dip's width follow the AGC state the gain updates were shut in? Receive only.   sudo python3 -I dcstate.py OUT.json [cycles]
# 160 MS/s, 6130 MHz, both chains, measured at LNA 4, LPF 7. STEP: CSD +0x3ec [30:28] of the chain, taken for the AGC's LNA step.
import fcntl, json, mmap, os, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4')
N = 8192; WIN = np.hanning(N); af = np.abs(np.fft.fftfreq(N) * 160); BAND = [(af >= x - w) & (af <= x + w) for x, w in ((.05, .03), (.2, .05), (.5, .1), (1, .2))]; SIDE = (af >= 3) & (af <= 5)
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
def dip(spectra=40, skip=.015):                         # dB at 0.05 0.2 0.5 1 MHz off centre against 3-5 MHz, and that side level; None: no samples
    signal.setitimer(signal.ITIMER_REAL, 4)
    try:
        fcntl.ioctl(fd, 0x40085301, struct.pack('II', 160, 6130)); t0 = time.monotonic(); P = []; acc = []; have = 0; last = None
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
def off(d, e): return d is None or e is None or abs(d[1] - e[1]) > 1.5 or abs(d[2] - e[2]) > 1.2 or abs(d[4] - e[4]) > 1.5

import random
TMAX = (2.0, 8.0)                                       # longest wait for a gain update, and for the last one after shutting
def gain(l, p, man=1): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', man, l, p, 0))
def state(): return [op(0x83000000 + (c << 16) + o) for c in (0, 1) for o in (0x3e0, 0x3e4, 0x3ec, 0x3f0)]
def step(s, c): return s[4 * c + 2] >> 28 & 7
def both():
    o = []
    for c in (0, 1): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c)); o.append(dip(24))
    if None in o: raise SystemExit('no samples')
    return o
def show(s, d): return '   '.join(f'chain {c}: step {step(s, c)} {s[4*c]:08x} dip {d[c][1]:6.1f} {d[c][2]:6.1f}' for c in (0, 1))
R = {'cycles': []}; s0 = state(); gain(4, 7); d = both(); s1 = state(); R['start'] = [s0, s1, d]
print(f'  START  {show(s1, d)}{"" if s0 == s1 else "   STATE MOVED"}', flush=True)
if len(sys.argv) > 2:
    C = [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4), (4, 0), (4, 7), None] * 6; random.shuffle(C)
    for g in C:
        gain(*g) if g else gain(0, 0, 0)
        a = state(); op(0x83000124, 0x0f000000, 0x0f000000); t0 = time.monotonic(); k = 0
        while k < 3 and time.monotonic() - t0 < TMAX[0]:        # three gain updates seen
            b = state(); k += b != a; a = b
        op(0x83000124, 0x0f000000, 0); t1 = time.monotonic(); same = t1; a = state()
        while time.monotonic() - same < .4 and time.monotonic() - t1 < TMAX[1]:   # until the state stands still for 0.4 s
            b = state()
            if b != a: a = b; same = time.monotonic()
        gain(4, 7); d = both(); e = state(); R['cycles'].append([g, k, a, e, d, round(same - t1, 2)])
        print(f'  shut at {"LNA %d LPF %d" % g if g else "AGC        "} updates seen {k}, last one {same - t1:4.2f} s after   {show(e, d)}{"" if a == e else "   STATE MOVED"}', flush=True)
json.dump(R, open(sys.argv[1], 'w'))
