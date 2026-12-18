# mt-wifi-sdr evidence (FINDINGS "TX"): how long after the RST_CTRL pulse that ends a burst is receiving clean? Receive only.   sudo python3 -I rx_wait.py OUT.json REPS
# A pulse, a wait, then 0.4 s at 40 MS/s, chain 0, automatic gain; the waits rotate. Disturbed: zero runs of 20+ samples, or a 5 ms level over 3 dB off the capture's later median.
import fcntl, importlib.util, json, os, select, struct, sys, time
import numpy as np
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); buf = bytearray(4 << 20); po = select.poll(); po.register(fd, select.POLLIN); sx = lambda v: np.where(v >= 8192, v.astype(np.int32) - 16384, v.astype(np.int32))
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def cap(mhz):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, mhz)); t0 = time.monotonic(); b = bytearray()
    while time.monotonic() - t0 < 0.4:
        if not po.poll(1000): raise SystemExit('stall')
        n = os.readv(fd, [buf]); b += memoryview(buf)[:n]
    fcntl.ioctl(fd, 0x5302)
    while po.poll(1000) and os.readv(fd, [buf]) > 0: pass
    return t0, np.frombuffer(bytes(b[:len(b) // 4 * 4]), '<u4')
fcntl.ioctl(fd, 0x40045306, struct.pack('I', 0)); W = [None, 0, 50, 100, 150, 200, 300]; out = []; B = os.environ.get('BURST')      # BURST=FILE.cs16: TRANSMITS 0.05 s bursts (5805 MHz, lowest power, owner-approved tests only) and receives straight after each
if B: sp = importlib.util.spec_from_file_location('t', os.environ.get('REPO', os.path.dirname(os.path.abspath(__file__)) + '/../..') + '/tools/sdr_tx.py'); T = importlib.util.module_from_spec(sp); sp.loader.exec_module(T); data = open(B, 'rb').read(1000000); W = [None, 0]
for mhz, reps in ((5805, int(sys.argv[2])),) if B else ((5805, int(sys.argv[2])), (5190, int(sys.argv[2]) // 2), (2437, int(sys.argv[2]) // 2)):
    cap(mhz)
    for r in range(reps):
        for k in range(len(W)):
            w = W[(k + r) % len(W)]; time.sleep(0.5); tp = time.monotonic()
            if B and w is not None: os.close(fd); r2 = T.burst(data, 5e6); fd = os.open('/dev/mt7921_sdr', os.O_RDWR); po = select.poll(); po.register(fd, select.POLLIN); assert not r2['errno'] and r2['end'] == 1, r2; tp = time.monotonic()
            elif w is not None: op(0x83080014, 0xffffffff, 0x38048); op(0x83080014, 0xffffffff, 0); tp = time.monotonic(); time.sleep(w / 1e3)
            t0, x = cap(mhz); p = sx((x >> 16) & 0x3fff).astype('f4') ** 2 + sx(x & 0x3fff).astype('f4') ** 2; n = len(p) // 200000; L = 10 * np.log10(np.median(p[:n * 200000].reshape(n, -1)[:, ::8], 1) + 1); z = np.flatnonzero(np.diff(np.r_[0, (x == 0).astype(np.int8), 0])); run = z[1::2] - z[::2]; zt = z[::2][run >= 20] / 40e3
            late = np.median(L[n // 2:]); bad = np.flatnonzero(np.abs(L[:n // 2] - late) > 3); out.append(dict(mhz=mhz, wait=w, start=(t0 - tp) * 1e3, zruns=len(zt), zlast=float(zt[-1]) if len(zt) else 0, lvl=float((bad[-1] + 1) * 5) if len(bad) else 0, first=float(L[0] - late)))
json.dump(out, open(sys.argv[1], 'w'))
for mhz in (5805,) if B else (5805, 5190, 2437):
    for w in W:
        q = [o for o in out if o['mhz'] == mhz and o['wait'] == w]; d = [max(o['zlast'], o['lvl']) for o in q]; print(f"{mhz} MHz, {'no pulse' if w is None else 'after a burst' if B else f'wait {w} ms':12s}: {len(q)} captures, disturbed {sum(x > 0 for x in d)} (zero runs in {sum(o['zruns'] > 0 for o in q)}); started {np.median([o['start'] for o in q]):.0f} ms after it; disturbed until, ms after the start: {sorted(round(x) for x in d if x)[-6:]}; first 5 ms against later: {np.median([o['first'] for o in q]):+.1f} dB")
