# mt-wifi-sdr evidence: one chain 10 or 16 dB too high for a whole SDR session: is it a left-over digital gain? Receive only.
# Repeats the sequence of sessions.py (one chain at a time, band change before most starts) and checks the level at every start.
#   sudo python3 -I onset.py OUT.json
# Level = 5 % point of 51 us blocks (steady noise; Wi-Fi bursts don't count), DC removed. Dual tap: before the digital gain. Single tap: after it.
import fcntl, json, mmap, os, struct, sys
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open(D + 'phy', os.O_RDWR); rf = os.open(D + 'rf', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4'); R = {}
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def rfr(p, r): os.write(rf, f'{p:x} {r:x}'.encode()); return int(os.pread(rf, 32, 0).split()[1], 16)
def chain(c): fcntl.ioctl(fd, 0x40045306, struct.pack('I', c))
def gain(l, p, d=0, man=1): fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', man, l, p, d))
def cx(w):
    i = ((w >> 16) & 0x3fff).astype('i4'); q = (w & 0x3fff).astype('i4'); return np.where(i >= 8192, i - 16384, i) + 1j * np.where(q >= 8192, q - 16384, q)
def cap(c, mhz, blocks=3000, rate=40, look=False):           # {chain: (5 %, 50 %, 99.9 %)} in dBFS
    chain(c); fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, mhz)); n = 0; W = []
    if look: [rfr(p, 0x160) for p in (0, 1)]           # sessions.py read the filter width here
    while n < 600: n += os.readv(fd, [buf]) // 8192     # 30 ms to settle
    n = 0
    while n < blocks: k = os.readv(fd, [buf]) // 8192; W.append(A[:k * 2048].copy()); n += k
    fcntl.ioctl(fd, 0x5302); w = np.concatenate(W); out = {}
    for j in ((0, 1) if c == 2 else (c,)):
        z = cx(w[j::2] if c == 2 else w); z = z[:len(z) // 2048 * 2048].reshape(-1, 2048); z = z - z.mean(1, keepdims=True)
        out[j] = [round(float(x), 2) for x in np.percentile(10 * np.log10((np.abs(z) ** 2).mean(1) / 8192 ** 2 / 2 + 1e-12), (5, 50, 99.9))]
    return out
def three(mhz): d = cap(2, mhz); return {'dual': [d[0], d[1]], 'single': [cap(0, mhz)[0], cap(1, mhz)[1]]}
def say(name, m):
    R[name] = m; off = [m['single'][c][0] - m['dual'][c][0] for c in (0, 1)]
    print(f'  {name:34s}' + '   '.join(f'ch{c} dual {m["dual"][c][0]:6.1f} single {m["single"][c][0]:6.1f} (99.9 %: {m["dual"][c][2]:6.1f} {m["single"][c][2]:6.1f}) diff {off[c]:+5.1f}' for c in (0, 1)), flush=True); return off
GATE = 0x83000124; F = 0x0f000000
CSD = [0x83000000 + (c << 16) + o for c in (0, 1) for o in [0xc4, 0xd0, 0xd4, 0x150, 0x16c] + list(range(0x100, 0x140, 4))]
def regs(name): R[name] = {f'{a:08x}': f'{op(a):08x}' for a in CSD} | {f'rf{p}{a:03x}': f'{rfr(p, a):08x}' for p in (0, 1) for a in (0x768, 0x160, 0x76c, 0x764)}

REF = {(0, 5250): -61.1, (0, 6185): -60.5, (1, 5250): -63.3, (1, 6185): -58.4}      # 5 % points at LNA 3, LPF 0, 40 MS/s, from latch.py's 20 sessions
def start(rate, mhz): fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, mhz))
def stop(): fcntl.ioctl(fd, 0x5302)
def diagnose():
    regs('regs when bad')
    for c in (0, 1): print(f'  single ch{c} 5250: {cap(c, 5250)[c]}  2412: {cap(c, 2412)[c]}', flush=True)
    say('5250, dual first', three(5250)); say('5250 again', three(5250)); say('6185', three(6185)); say('2412 (traffic)', three(2412))
    for d in (-8, 8): gain(3, 0, d); say(f'digital {d:+d}', three(5250))
    for l, p in ((0, 0), (4, 0), (3, 4)): gain(l, p); say(f'lna {l} lpf {p}', three(5250))
    gain(3, 0); say('same gain again', three(5250))
    gain(3, 0, 0, 0); gain(3, 0); say('auto, then manual', three(5250))
    gain(3, 0); op(GATE, F, F); op(GATE, F, 0); say('gate open and closed', three(5250))
    op(GATE, F, F); gain(3, 0); op(GATE, F, 0); say('gate open, gain, gate closed', three(5250))
    op(GATE, F, F); gain(3, 0); say('gate open', three(5250)); op(GATE, F, 0); say('gate closed after a stream', three(5250)); regs('regs at the end')
def run():
    gain(3, 0); cap(0, 5190, 400, 80); T = []; R['trace'] = T
    for c in (0, 1):
        chain(c); cur = 5190
        for m in (6185, 5250, 2484, 6185, 2484, 5250):
            for rate in (40, 80, 160):
                if cur == m: start(40, {6185: 5190, 5250: 2484, 2484: 6185}[m]); stop()
                for k in (0, 1):
                    v = cap(c, m, 1600, rate, k == 0)[c]; cur = m; T.append([c, m, rate, k, *v]); d = v[0] - REF.get((c, m), v[0]) if rate == 40 else 0
                    if abs(d) > 4: print(f'  BAD chain {c} {d:+.1f} dB, first seen at start {len(T)}: {m} MHz {rate} MS/s; the two before: {T[-3:-1]}', flush=True); R['bad'] = [c, d, len(T)]; diagnose(); return
    for m in (5250, 6185):
        o = say(f'{m} MHz at the end', three(m))
        if max(map(abs, o)) > 4: print('  BAD at the end', o, flush=True); R['bad'] = o; diagnose(); return
    print('  good,', len(T), 'starts', flush=True); R['bad'] = None
regs('regs before any gain')
try: run()
finally: json.dump(R, open(sys.argv[1], 'w'))
