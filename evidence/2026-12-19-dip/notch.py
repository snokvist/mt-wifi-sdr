# mt-wifi-sdr evidence: the dip at the centre, by the way the frequency was reached. Receive only.   sudo TABLES=driver/sdr_tables.h python3 -I notch.py OUT.json
# dB at 0.05 / 0.2 / 0.5 / 1 / 2 MHz off centre (both sides) against 3-5 MHz off, median over 8192-point spectra, chain 0, LNA 4, LPF 7, no DC removal.
import fcntl, json, mmap, os, random, re, struct, sys, time
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open(D + 'phy', os.O_RDWR); rf = os.open(D + 'rf', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4'); N = 8192; WIN = np.hanning(N); R = {}
REG = sorted({(int(a), int(b, 16)) for a, b in re.findall(r'\{ ([01]), (0x[0-9a-f]+),? ', open(os.environ['TABLES']).read())} | {(p, 0x768) for p in (0, 1)})
def rfr(p, r): os.write(rf, f'{p:x} {r:x}'.encode()); return int(os.pread(rf, 32, 0).split()[1], 16)
def start(rate, m): fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, m))
def stop(): fcntl.ioctl(fd, 0x5302)
def tune(m): fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', m * 1000000))
def gain(): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 1, 4, 7, 0))
def drain(t):
    e = time.monotonic() + t
    while time.monotonic() < e: os.readv(fd, [buf])
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
SLOT = (0.05, 0.2, 0.7, 1.5, 3.0)        # seconds after the start or the retune
def dip(rate, slots=SLOT):
    f = (np.fft.fftfreq(N) * rate); af = np.abs(f); t0 = time.monotonic(); out = []
    for a, b in zip(slots, slots[1:]):
        P = []; acc = []; have = 0; last = None
        while (now := time.monotonic() - t0) < b:
            n = os.readv(fd, [buf]) // 8192 * 2048; k = struct.unpack('I', fcntl.ioctl(fd, 0x80045308, bytes(4)))[0]
            if k != last: acc = []; have = 0; last = k          # a break: only unbroken samples go into one spectrum
            if now < a or len(P) >= 200: acc = []; have = 0; continue
            acc.append(A[:n].copy()); have += n
            if have >= N: P.append(np.abs(np.fft.fft(cx(np.concatenate(acc)[:N]) * WIN)) ** 2); acc = []; have = 0
        if not P: raise SystemExit('no unbroken spectrum')
        p = np.median(P, 0); side = np.median(p[(af >= 3) & (af <= 5)]); w = max(.02, 1.5 * rate / N)
        out.append([round(float(10 * np.log10(np.mean(p[np.abs(af - x) <= w]) / side)), 1) for x in (.05, .2, .5, 1, 2)])
    return out
def regs(): return [rfr(*x) for x in REG]
OTHER = {5500: (5430, 2450), 6130: (6015, 5250)}
W = {'START from the same band': lambda r, m, o, b: (start(r, o), drain(.2), stop(), start(r, m)),
     'START from another band': lambda r, m, o, b: (start(r, b), drain(.2), stop(), start(r, m)),
     'TUNE while stopped, START': lambda r, m, o, b: (start(r, o), drain(.2), stop(), tune(m), start(r, m)),
     'TUNE in the stream': lambda r, m, o, b: (start(r, o), drain(.7), tune(m)),
     'TUNE in the stream, STOP, START': lambda r, m, o, b: (start(r, o), drain(.7), tune(m), drain(.2), stop(), start(r, m)),
     'TUNE in the stream, STOP, GAIN, START': lambda r, m, o, b: (start(r, o), drain(.7), tune(m), drain(.2), stop(), gain(), start(r, m)),
     'START again, not tuned': lambda r, m, o, b: (start(r, m), drain(.7), stop(), start(r, m))}
gain(); fcntl.ioctl(fd, 0x40045306, struct.pack('I', 0)); DUMP = []
for rate, m in ((40, 5500), (160, 6130), (40, 6130), (160, 5500)):
    print(f'{m} MHz, {rate} MS/s: dB at 0.05 0.2 0.5 1 2 MHz off centre, {", ".join(f"{a}-{b} s" for a, b in zip(SLOT, SLOT[1:]))}', flush=True); T = {w: [] for w in W}
    for _ in range(2):
        for w in random.sample(list(W), len(W)):
            W[w](rate, m, *OTHER[m]); d = dip(rate); T[w].append(d); DUMP.append([m, rate, w, d[-1], regs()]); stop()
    for w, t in T.items():
        for d in t: print(f'  {w:38s} ' + '   '.join(' '.join(f'{x:6.1f}' for x in s) for s in d), flush=True)
    R[f'{m} {rate}'] = T
print('how long: START at 5500, then 15 s'); start(40, 5500); tune(5430); drain(.5); tune(5500); R['long'] = dip(40, (0.05, 1, 3, 6, 10, 15)); stop(); print('  after a TUNE in the stream, to 1, 3, 6, 10, 15 s: ' + '   '.join(' '.join(f'{x:6.1f}' for x in s) for s in R['long']), flush=True)
R['dump'] = DUMP; json.dump(R, open(sys.argv[1], 'w'))
