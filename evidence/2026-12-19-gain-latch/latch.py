# mt-wifi-sdr evidence: one chain 10 or 16 dB too high for a whole SDR session: is it a left-over digital gain? Receive only.
#   sudo python3 -I latch.py OUT.json FULL      FULL 1: run the diagnosis also when the session is good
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
def three(mhz): d = cap(2, mhz); return {'dual': [d[0], d[1]], 'single': [cap(0, mhz)[0], cap(1, mhz)[1]]}
def say(name, m):
    R[name] = m; off = [m['single'][c][0] - m['dual'][c][0] for c in (0, 1)]
    print(f'  {name:34s}' + '   '.join(f'ch{c} dual {m["dual"][c][0]:6.1f} single {m["single"][c][0]:6.1f} (99.9 %: {m["dual"][c][2]:6.1f} {m["single"][c][2]:6.1f}) diff {off[c]:+5.1f}' for c in (0, 1)), flush=True); return off
GATE = 0x83000124; F = 0x0f000000
CSD = [0x83000000 + (c << 16) + o for c in (0, 1) for o in [0xc4, 0xd0, 0xd4, 0x150, 0x16c] + list(range(0x100, 0x140, 4))]
def regs(name): R[name] = {f'{a:08x}': f'{op(a):08x}' for a in CSD} | {f'rf{p}{a:03x}': f'{rfr(p, a):08x}' for p in (0, 1) for a in (0x768, 0x160, 0x76c, 0x764)}
regs('regs before any gain'); gain(3, 0); regs('regs after gain')
offs = [say(f'{m} MHz', three(m)) for m in (5250, 6185, 5500, 2484)]
bad = [max(abs(o[c]) for o in offs[:3]) > 4 for c in (0, 1)]; R['bad'] = bad; print('  ' + ('BAD chain ' + ' '.join(str(c) for c in (0, 1) if bad[c]) if any(bad) else 'good'), flush=True)
if any(bad) or sys.argv[2] == '1':
    say('2412 MHz (traffic)', three(2412))
    for d in (-8, 8, 16): gain(3, 0, d); say(f'digital {d:+d}', three(5250))
    for l, p in ((0, 0), (4, 0), (3, 4)): gain(l, p); say(f'lna {l} lpf {p}', three(5250))
    gain(3, 0); say('same gain again', three(5250))
    gain(3, 0, 0, 0); gain(3, 0); say('auto, then manual', three(5250))
    op(GATE, F, F); gain(3, 0); op(GATE, F, 0); say('gate open, gain, gate closed', three(5250))
    gain(3, 0); op(GATE, F, F); op(GATE, F, 0); say('gate open and closed', three(5250))
    op(GATE, F, F); gain(3, 0); say('gate open', three(5250)); op(GATE, F, 0); say('gate closed after a stream', three(5250)); regs('regs at the end')
json.dump(R, open(sys.argv[1], 'w'))
