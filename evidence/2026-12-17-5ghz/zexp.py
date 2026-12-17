# mt-wifi-sdr evidence (FINDINGS.md "5 GHz, chain 1"); needs SDR mode and /sys/kernel/debug/mt7921_sdr. Run with python3 -I.
import fcntl, os, struct, sys, time, numpy as np
START, STOP, GAIN = 0x40085301, 0x5302, 0x40105304
D = '/sys/kernel/debug/mt7921_sdr/phy'
def phy(a, c=0, s=0):
    open(D, 'w').write(f'{a:x} {c:x} {s:x}'); return int(open(D).read().split()[1], 16)
def cap(fd, mhz=2412, secs=1.0):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, mhz))
    t0 = time.monotonic(); b = bytearray()
    while time.monotonic() - t0 < secs + 0.2:
        x = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.2: b += x
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20): pass
    w = np.frombuffer(bytes(b), '<u4'); z = (w == 0).astype(np.int8)
    d = np.diff(np.concatenate(([0], z, [0]))); L = np.flatnonzero(d == -1) - np.flatnonzero(d == 1)
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    p = (i.astype(float)**2 + q**2)[:len(w)//1024*1024].reshape(-1, 1024).mean(1)
    on = p > 10*np.percentile(p, 10)
    return f'runs>=16 {(L>=16).sum():5d}/s, floor {10*np.log10(np.percentile(p,10)):5.1f} dB, busy {on.mean()*100:4.1f} %'
exps = {
  'baseline': [],
  'coarse AGC force d0[27:24]=f': [(0x830000d0, 0x0f000000, 0x0f000000), (0x830100d0, 0x0f000000, 0x0f000000)],
}
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
try:
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 9, 12))
    for name in ['baseline', 'coarse AGC force d0[27:24]=f', 'baseline']:
        saved = [(a, phy(a)) for a, c, s in exps[name]]
        for a, c, s in exps[name]: phy(a, c, s)
        print(f'{name:32s} {cap(fd)}')
        for a, v in saved: phy(a, 0xffffffff, v)
finally:
    os.close(fd)
