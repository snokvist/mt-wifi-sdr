# mt-wifi-sdr evidence (FINDINGS "TX"), results.txt 112: does the card receive the same with its MAC receiver off (ARB_SCR 0x820e3000 bit 9)? Receive only.   sudo python3 -I rxoff_rx.py OUT.json REPS
# Receiver on / off in turn, after nothing or after an RST_CTRL pulse (what a TX burst ends with), automatic and manual gain, four centres. Automatic gain starts from the lowest manual gain.
import fcntl, json, os, select, signal, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = bytearray(4 << 20); N = 256; win = np.hanning(N).astype('f4')
po = select.poll(); po.register(fd, select.POLLIN)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
gain = lambda m, l=0, f=0: fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', m, l, f, 0)); sx = lambda v: np.where(v >= 8192, v.astype(np.int32) - 16384, v.astype(np.int32))
signal.signal(signal.SIGTERM, lambda *a: sys.exit('stopped'))
def cap(mhz, secs=0.3, chain=0):
    fcntl.ioctl(fd, 0x40045306, struct.pack('I', chain)); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, mhz)); b = bytearray(); t = time.monotonic()
    while time.monotonic() - t < secs:
        if not po.poll(1000): print(f'STALL: no samples for 1 s at {mhz} MHz, chain {chain}, after {len(b)} bytes; streaming {struct.unpack("<QQQ7I4x", fcntl.ioctl(fd, 0x80385303, bytes(56)))}', flush=True); break
        n = os.readv(fd, [buf]); b += memoryview(buf)[:n]
    fcntl.ioctl(fd, 0x5302)
    while po.poll(1000) and os.readv(fd, [buf]) > 0: pass
    return np.frombuffer(bytes(b[:len(b) // 4 * 4]), '<u4')
def look(w):
    i, q = sx((w >> 16) & 0x3fff), sx(w & 0x3fff); p = i.astype('f4') ** 2 + q.astype('f4') ** 2; s = 800000; z = np.flatnonzero(np.diff(np.r_[0, (w == 0).astype(np.int8), 0])); run = z[1::2] - z[::2] if len(z) else np.array([0])
    med = [round(float(10 * np.log10(np.median(p[k:k + s:16]) + 1)), 2) for k in range(0, len(p) - s + 1, s)]; x = (i[-1024000:] + 1j * q[-1024000:]).astype('c8').reshape(-1, N)
    psd = np.percentile(np.abs(np.fft.fft(x * win, axis=1)) ** 2, 30, axis=0); return dict(med=med, mean=float(10 * np.log10(p.mean() + 1)), zrun=int(run.max()), zruns=int((run >= 20).sum()), clip=float(np.mean((np.abs(i) > 8000) | (np.abs(q) > 8000))), psd=[round(float(v), 2) for v in 10 * np.log10(np.fft.fftshift(psd) + 1)])
arb = op(0x820e3000); assert not arb & 0x200; out = []
try:
    for mhz in (2437, 5190, 5805, 5995):
        print(time.strftime('%T'), mhz, flush=True); cap(mhz, 0.1)
        for mode in ('auto', 'manual'):
            for pulse in (0, 1):
                for r in range(int(sys.argv[2])):
                    for off in ((0, 1) if r % 2 == 0 else (1, 0)):
                        op(0x820e3000, 0x200, 0x200 * off); gain(1, 0, 0); gain(1, 4, 2) if mode == 'manual' else gain(0); time.sleep(0.4)
                        if pulse: op(0x83080014, 0xffffffff, 0x38048); op(0x83080014, 0xffffffff, 0)
                        out.append(dict(mhz=mhz, mode=mode, pulse=pulse, off=off, **look(cap(mhz)))); assert bool(op(0x820e3000) & 0x200) == bool(off)
        for off in (0, 1): op(0x820e3000, 0x200, 0x200 * off); time.sleep(0.4); print(f'both chains, receiver {"off" if off else "on"}', flush=True); w = cap(mhz, 0.3, 2); n = len(w) // 2 * 2; out += [] if n < 4e6 else [dict(mhz=mhz, mode=f'both, chain {c}', pulse=0, off=off, **look(w[c:n:2])) for c in (0, 1)]
finally: json.dump(out, open(sys.argv[1], 'w')); gain(0); op(0x820e3000, 0x200, 0); print('ARB_SCR back:', op(0x820e3000) == arb)
key = lambda o: (o['mhz'], o['mode'], o['pulse'])
print('median level (dB) in the first 20 ms / 20-100 ms / after 180 ms, spread of the last; zero runs of 20+; clipped')
for k in sorted({key(o) for o in out}):
    for off in (0, 1):
        q = [o for o in out if key(o) == k and o['off'] == off and len(o['med']) > 12]
        if not q: continue
        a = np.array([o['med'][:13] for o in q]); late = a[:, 9:].mean(1)
        print(f"{k[0]} {k[1]:14s} {'pulse' if k[2] else 'none ':5s} receiver {'off' if off else 'on ':3s}: {np.median(a[:, 0]):5.1f} / {np.median(a[:, 1:5]):5.1f} / {np.median(late):5.1f} ({late.min():.1f} to {late.max():.1f}); mean {np.median([o['mean'] for o in q]):5.1f}; zero runs {[o['zruns'] for o in q]}; clipped {max(o['clip'] for o in q):.1e}")
    if k[1] == 'manual': P = [np.median([o['psd'] for o in out if key(o) == k and o['off'] == off], 0) for off in (0, 1)]; d = P[1] - P[0]; print(f'      spectrum off minus on: median {np.median(d):+.2f} dB, 5-95 % {np.percentile(d, 5):+.2f} to {np.percentile(d, 95):+.2f}')
