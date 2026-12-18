#!/usr/bin/env python3
"""Does TUNE on a running stream cause the card's sample gaps? Alternating 30 s blocks:
 tune: another centre in the band every 40 ms; same: TUNE to the same centre every 40 ms; idle: no TUNE."""
import fcntl, os, select, struct, sys, threading, time, collections
START, STOP, INFO = 0x40085301, 0x5302, None
fd = os.open('/dev/mt7921_sdr', os.O_RDWR | os.O_NONBLOCK)
_IOC = lambda d, n, sz: d << 30 | sz << 16 | ord('S') << 8 | n
INFO = _IOC(2, 3, struct.calcsize('=QQQIIIIIII') + 4)   # struct mt7921_sdr_info, padded to 8
GAIN, TUNE, CHAIN, START, STOP = _IOC(1, 4, 16), _IOC(1, 5, 8), _IOC(1, 6, 4), _IOC(1, 1, 8), _IOC(0, 2, 0)
def info():
    b = bytearray(56); fcntl.ioctl(fd, INFO, b); v = struct.unpack_from('=QQQIIIIIII', b)
    return v[2], v[3], v[4]                             # drops, seq_gaps, dev_gaps
run = True; nread = 0
def reader():
    global nread
    buf = bytearray(1 << 20); p = select.poll(); p.register(fd, select.POLLIN)
    while run:
        if p.poll(50):
            try: nread += os.readv(fd, [buf])
            except BlockingIOError: pass
fcntl.ioctl(fd, CHAIN, struct.pack('I', 2)); fcntl.ioctl(fd, GAIN, struct.pack('IIIi', 1, 4, 2, 0)); fcntl.ioctl(fd, START, struct.pack('II', 40, 5190))
th = threading.Thread(target=reader); th.start()
F = [5190 + 40 * i for i in range(17)]; tot = collections.defaultdict(lambda: [0, 0, 0.0]); last = info(); k = 0; dur = []
print('start', last, flush=True)
try:
    for block in range(int(sys.argv[1]) if len(sys.argv) > 1 else 20):
        kind = ('idle', 'tune', 'idle', 'same')[block % 4]; end = time.monotonic() + 30; t_last = None; hz = 5190 if kind != 'tune' else None
        while (now := time.monotonic()) < end:
            if kind != 'idle' and (t_last is None or now - t_last >= 0.04):
                if kind == 'tune': k += 1; hz = F[k % len(F)]
                a = time.monotonic(); fcntl.ioctl(fd, TUNE, struct.pack('Q', hz * 10**6)); t_last = a; b = time.monotonic(); dur.append(b - a); tot[kind][0] += 1
            i = info()
            if i != last:
                t = time.monotonic(); n = i[2] - last[2]; tot[kind][1] += n
                print(f'{kind} {hz}: +{n} device gaps, +{i[1]-last[1]} seq gaps, +{i[0]-last[0]} B dropped, ' + (f'{(t-t_last)*1e3:.1f} ms after the TUNE began ({(b-a)*1e3:.1f} ms long)' if t_last else 'no TUNE'), flush=True)
                last = i
            time.sleep(0.0005)
        tot[kind][2] += 30
finally:
    run = False; th.join(); fcntl.ioctl(fd, STOP)
for k2, (n, g, s) in tot.items(): print(f'{k2}: {n} TUNEs, {g} device gaps in {s:.0f} s')
dur.sort(); print(f'TUNE takes median {dur[len(dur)//2]*1e3:.1f} ms, max {dur[-1]*1e3:.1f} ms; read {nread/1e9:.1f} GB')
