"""Receive check without files: every chain mode, rate and band; counters, true width, zero runs; then 60 s (or SECS) with both chains.
usage: two.py mt7921|mt7922 [SECS]"""
import fcntl, os, struct, sys, time, numpy as np
START, STOP, INFO, GAIN, TUNE, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40085305, 0x40045306
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); bad = 0
def iq(w): return (((((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000) + 1j * (((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000)).astype(np.complex64)
def run(chain, rate, mhz, secs=0.5, look=True):
    global bad
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', chain)); fcntl.ioctl(fd, TUNE, struct.pack('<Q', mhz * 10**6)); fcntl.ioctl(fd, START, struct.pack('<II', rate, mhz))
    want = rate * 4e6 * (2 if chain == 2 else 1); n = 0; buf = []; t0 = time.monotonic(); c0 = os.times()
    while time.monotonic() - t0 < secs:
        b = os.read(fd, 4 << 20); n += len(b)
        if look and time.monotonic() - t0 > 0.2 and sum(map(len, buf)) < 32 << 20: buf.append(b)
    dt = time.monotonic() - t0; c1 = os.times(); fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    _, _, dr, sg, dg, bl, *_ = struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, INFO, bytes(56)))
    gapped = want > 330e6; ok = sg == 0 and bl == 0 and (gapped or (dr == 0 and dg == 0 and abs(n / dt / want - 1) < 0.02)); bad += not ok
    print(f'{"ok  " if ok else "FAIL"} chain {chain} {rate} MS/s {mhz}: {n/dt/1e6:.1f} of {want/1e6:.0f} MB/s, drops {dr} seq {sg} dev {dg} len {bl}{" (gapped by design)" if gapped else ""}, reader CPU {100*(c1[0]+c1[1]-c0[0]-c0[1])/dt:.0f} %')
    if not look: return
    w = np.concatenate([np.frombuffer(b, '<u4') for b in buf]); w = w[:len(w) // 2 * 2]
    for k, x in ([(0, w[0::2]), (1, w[1::2])] if chain == 2 else [(chain, w)]):
        z = np.concatenate(([0], (x == 0).view(np.int8), [0])); d = np.diff(z); L = np.flatnonzero(d == -1) - np.flatnonzero(d == 1)
        v = iq(x); m = v[:len(v) // 256 * 256].reshape(-1, 256); p = (np.abs(m) ** 2).mean(1); q = m[p <= np.percentile(p, 30)]
        s = np.fft.fftshift((np.abs(np.fft.fft(q * np.hanning(256), axis=1)) ** 2).mean(0)); s = 10 * np.log10(np.convolve(s, np.ones(9) / 9, 'same') / np.median(s))
        print(f'       ch{k} floor {10*np.log10(np.percentile(p,10)+1e-9):5.1f} dB, equal neighbours {np.mean(x[1:]==x[:-1])*100:.1f} %, longest zero run {L.max() if len(L) else 0}, noise at -45/-35/-20/+20/+35/+45 % of the rate:', ' '.join(f'{s[int(128+256*f)]:+.0f}' for f in (-.45, -.35, -.2, .2, .35, .45)), flush=True)
try:
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    for mhz in (2437, 5210) + ((6000,) if sys.argv[1] == 'mt7922' else ()):
        for chain in (0, 1, 2):
            for rate in (40, 80) + ((160,) if sys.argv[1] == 'mt7922' else ()): run(chain, rate, mhz)
    for mhz in (5210, 2437): run(2, 40, mhz, int(sys.argv[2]) if len(sys.argv) > 2 else 60, False)
finally: os.close(fd)
print('PASS' if not bad else f'FAIL: {bad}'); sys.exit(bad > 0)
