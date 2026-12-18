# park the MT7922 synth at MHZ (receive START/STOP only), then record bus 8 for 3 s at 5800 and report the strongest line within 5805 +- 0.2 MHz
import fcntl, json, os, struct, subprocess, sys
import numpy as np
RXT, OUT, MHZ = sys.argv[1], sys.argv[2], int(sys.argv[3])
if MHZ:
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, 0x40085301, struct.pack('<II', 40, MHZ)); fcntl.ioctl(fd, 0x5302)
    while os.read(fd, 4 << 20): pass
    os.close(fd)
pre = os.path.join(OUT, f'park{MHZ}')
subprocess.run([RXT, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800e6', '--rate', '2', '--gain', '30',
                '--seconds', '3', '--rec', pre, '--rec-format', 'u64'], capture_output=True, timeout=30)
m = json.load(open(pre + '.json')); nb = m['bank_samples']; fs = m['sample_rate']
w = np.fromfile(pre + '.u64', '<u8'); w = w[:len(w) // nb * nb].reshape(-1, nb)[50:450]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
win = np.hanning(nb); acc = 0
for b in w:
    acc = acc + np.abs(np.fft.fftshift(np.fft.fft((s12(b) + 1j * s12(b >> 12)) * win))) ** 2
p = acc / len(w) / win.sum() ** 2 / 2048 ** 2
fr = (m['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nb, 1 / fs))) / 1e6
k = np.flatnonzero(np.abs(fr - 5805) < 0.2); kt = k[np.argmax(p[k])]
print(f'synth parked {MHZ or "unchanged"}: strongest near 5805: {fr[kt]:.4f} MHz {10*np.log10(p[kt]):.1f} dBFS, median {10*np.log10(np.median(p)):.1f}')
os.remove(pre + '.u64')
