# mt-wifi-sdr evidence: MT7921_SDR_BREAKS, receive only.   sudo python3 -I breaks.py [MHZ]
# Does each number stand for one contiguous piece? Neighbouring samples are correlated (filtered noise), samples across a break are not: coherence of the word pair across
# every block border inside a piece, across every border between two pieces, and of a pair in the middle of each block. Also a paused reader (host ring full), odd read sizes, a gain restart.
import fcntl, mmap, os, select, struct, sys, time
import numpy as np
MHZ = int(sys.argv[1]) if len(sys.argv) > 1 else 5190; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); buf = mmap.mmap(-1, 4 << 20); A = np.frombuffer(buf, '<u4'); po = select.poll(); po.register(fd, select.POLLIN); bad = 0
def brk(): return struct.unpack('I', fcntl.ioctl(fd, 0x80045308, bytes(4)))[0]
def info(): return struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, 0x80385303, bytes(56)))
def cx(w): i, q = (w >> 16) & 0x3fff, w & 0x3fff; return np.where(i >= 8192, i.astype('i4') - 16384, i.astype('i4')) + 1j * np.where(q >= 8192, q.astype('i4') - 16384, q.astype('i4'))
def coh(a, b):
    if len(a) < 30: return f'too few ({len(a)})'
    z = a * b.conj(); z = z[np.abs(z) > 0] / np.abs(z[np.abs(z) > 0]); return f'{abs(z.mean()):.3f} of {len(a)} (chance {1 / np.sqrt(len(z)):.3f})'
def check(name, ok):
    global bad
    bad += not ok; print(f'  {"ok  " if ok else "FAIL"} {name}')
def run(rate, secs, pause=0):
    fcntl.ioctl(fd, 0x40085301, struct.pack('II', rate, MHZ)); W = []; ids = []; n = 0; t0 = time.monotonic(); paused = False; whole = True
    while time.monotonic() - t0 < secs:
        if pause and not paused and time.monotonic() - t0 > secs / 2: paused = True; time.sleep(pause)
        if not po.poll(1000): raise SystemExit('stall')
        k = os.readv(fd, [buf]); b = brk(); whole &= k % 8192 == 0; k //= 8192; n += k; W.append(A[:k * 2048].reshape(-1, 2048)[:, [0, 1000, 1001, 2047]].copy()); ids += [b] * k
    el = time.monotonic() - t0; fcntl.ioctl(fd, 0x5302)
    while po.poll(1000) and (k := os.readv(fd, [buf])) > 0: b = brk(); k //= 8192; n += k; W.append(A[:k * 2048].reshape(-1, 2048)[:, [0, 1000, 1001, 2047]].copy()); ids += [b] * k
    i = info(); w = cx(np.concatenate(W)); ids = np.array(ids, 'i8'); d = np.diff(ids); same = d == 0; L = np.diff(np.r_[0, np.flatnonzero(~same) + 1, len(ids)]); full = L[1:-1]
    print(f'{rate} MS/s, {el:.1f} s{f", reader paused {pause} s" if pause else ""}: {n} blocks = {n * 2048 / el / rate / 1e6:.0%}; INFO drops {i[2] // 8192} blocks, seq gaps {i[3]}, device gaps {i[4]}; breaks {ids[-1] - ids[0]} in {len(L)} pieces')
    if len(full): print(f'  piece, blocks of 2048: mean {full.mean():.1f}, median {np.median(full):.0f}, 1 % {np.percentile(full, 1):.0f}, min {full.min()}, max {full.max()}; mean {full.mean() * 2048 / rate / 1e3:.3f} ms; under 4 blocks {np.mean(full < 4):.2%}; whole 8192-sample banks keep {np.sum(full // 4 * 4) / full.sum():.1%}')
    w = w - w.mean(); print(f'  coherence: mid-block {coh(w[:, 1], w[:, 2])}; across a border inside a piece {coh(w[:-1, 3][same], w[1:, 0][same])}; across a break {coh(w[:-1, 3][~same], w[1:, 0][~same])}')
    check('reads are whole blocks', whole); check('numbers only go up, by one', bool(np.all((d == 0) | (d == 1)))); check('all blocks accounted for', n + i[2] // 8192 == i[0]); return i, ids
fcntl.ioctl(fd, 0x40045306, struct.pack('I', 0))
for rate in (40, 80): i, ids = run(rate, 5); check('no break', ids[-1] == ids[0] and not i[2] and not i[3] and not i[4])
i, ids = run(160, 8); check('as many breaks as device gaps, without drops', i[2] == 0 and i[3] == 0 and 0 <= i[4] - (ids[-1] - ids[0]) <= 1)
last = ids[-1]; i, ids = run(160, 4, 0.6); check('drops and breaks', i[2] > 0 and ids[-1] > ids[0]); check('a new stream has a new number', ids[0] == last + 1)
i, ids = run(40, 4, 1.0); check('drops and at least one break', i[2] > 0 and ids[-1] > ids[0])
# odd read sizes at 160: pieces must still be whole blocks; then a gain restart under the reader
fcntl.ioctl(fd, 0x40085301, struct.pack('II', 160, MHZ)); P = {}; v = [memoryview(buf)[:s] for s in (5000, 12, 8196, 300000)]
for k in range(20000): m = os.readv(fd, [v[k % 4]]); b = brk(); P[b] = P.get(b, 0) + m
q = list(P.values())[:-1]; check(f'{len(q)} pieces read in odd sizes are whole blocks', len(q) > 10 and all(x % 8192 == 0 for x in q)); fcntl.ioctl(fd, 0x5302)
fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, MHZ)); os.readv(fd, [buf]); a = brk(); fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 0, 0, 0, 0)); os.readv(fd, [buf]); check('a gain restart is a break', brk() != a); fcntl.ioctl(fd, 0x5302)
# restarts by another thread while this one waits in read(): no early end, every piece whole blocks, a new number each time
import threading
N = 25; stop = []; first = brk()
def turn():
    for k in range(N): time.sleep(0.1); fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 1, k % 5, 0, 0))
    time.sleep(0.1); fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 0, 0, 0, 0)); time.sleep(0.1); stop.append(1); fcntl.ioctl(fd, 0x5302)
fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, MHZ)); th = threading.Thread(target=turn); th.start(); seen = {}; early = 0
while True:
    m = os.readv(fd, [buf])
    if not m:
        if stop: break
        early += 1; time.sleep(0.001); continue
    b = brk(); seen[b] = seen.get(b, 0) + m
th.join(); i = info(); check(f'{N + 1} restarts during read(): {len(seen)} numbers, {early} early ends, seq gaps {i[3]}', len(seen) == N + 2 and max(seen) - min(seen) == N + 1 and not early and not i[3]); check('whole blocks only', all(v % 8192 == 0 for v in seen.values()))
print('FAILED' if bad else 'PASS', bad)
