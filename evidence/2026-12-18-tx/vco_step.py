# mt-wifi-sdr evidence (FINDINGS "TX"). Is the synthesizer phase-locked in SDR mode? No TX: the MT7922 is tuned to
# 5805 MHz (receive START/STOP) and its own RX LO leak is watched by the RTL8812BU on bus 8 (receive only, 5800 MHz,
# gain 30) while the VCO band code (port 1 0xc04/0xc08 [31:21]) is stepped and the word re-loaded (0xc68 LOAD).
# A locked loop keeps the frequency; a free-running VCO jumps. Originals are written back at the end.
# usage: sudo python3 -I vco_step.py RXTEST OUTDIR [STEPS e.g. 0,1,2,-1,-2,4,-4,0]
import fcntl, json, os, struct, subprocess, sys, time
import numpy as np
RXT, OUT = sys.argv[1:3]
STEPS = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else '0,1,2,-1,-2,4,-4,0').split(',')]
RF, DWELL = '/sys/kernel/debug/mt7921_sdr/rf', 3.0


def rfrd(reg):
    with open(RF, 'w') as f:
        f.write(f'1 {reg:x}')
    return int(open(RF).read().split()[1], 16)


def rfwr(reg, v):
    with open(RF, 'w') as f:
        f.write(f'1 {reg:x} {v:x}')


fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, 0x40085301, struct.pack('<II', 40, 5805)); fcntl.ioctl(fd, 0x5302)
while os.read(fd, 4 << 20): pass
os.close(fd)
c04, c08, c68 = rfrd(0xc04), rfrd(0xc08), rfrd(0xc68)
print(f'5805: c04 {c04:08x} (code {c04 >> 21:#x}) c08 {c08:08x} (code {c08 >> 21:#x}) c68 {c68:08x}', flush=True)
pre = os.path.join(OUT, 'vco')
rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800e6', '--rate', '2', '--gain', '30',
                       '--seconds', str(DWELL * len(STEPS) + 4), '--rec', pre, '--rec-format', 'u64'],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(3.0)
marks = []
try:
    for d in STEPS:
        rfwr(0xc04, (c04 & 0x1fffff) | ((c04 >> 21) + d & 0x7ff) << 21)
        rfwr(0xc08, (c08 & 0x1fffff) | ((c08 >> 21) + d & 0x7ff) << 21)
        rfwr(0xc68, 0x80000000 | (c68 & 0x7fffffff))
        marks.append((d, time.time()))
        time.sleep(DWELL)
finally:
    rfwr(0xc04, c04); rfwr(0xc08, c08); rfwr(0xc68, 0x80000000 | (c68 & 0x7fffffff))
    print(f'restored c04 {rfrd(0xc04):08x} c08 {rfrd(0xc08):08x}', flush=True)
rx.wait(timeout=60)
m = json.load(open(pre + '.json')); nb = m['bank_samples']; fs = m['sample_rate']
idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
w = np.fromfile(pre + '.u64', '<u8'); nk = min(len(idx), len(w) // nb); w = w[:nk * nb].reshape(nk, nb); idx = idx[:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
fr = (m['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nb, 1 / fs))) / 1e6
keep = (np.abs(fr - 5805) < 5) & (np.abs(fr - 5800) > 0.03)
res = []
for d, t in marks:
    for a, b in ((t + 0.1, t + 1.0), (t + 2.0, t + DWELL - 0.1)):
        sel = np.flatnonzero((idx['t'] >= a) & (idx['t'] < b) & ((idx['fl'] & 1) == 0))[:80]
        x = np.stack([s12(w[k]) + 1j * s12(w[k] >> 12) for k in sel]) * np.hanning(nb)
        P = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, axis=0) / (np.hanning(nb).sum() * 2048) ** 2
        j = np.flatnonzero(keep)[np.argmax(P[keep])]
        res.append((d, round(a - t, 1), round(float((fr[j] - 5805) * 1e3)), round(float(10 * np.log10(P[j - 4:j + 5].sum())), 1)))
        print(f'band code {d:+d}, {a - t:.1f}-{b - t:.1f} s: strongest {(fr[j] - 5805) * 1e3:+.0f} kHz from 5805, '
              f'{10 * np.log10(P[j - 4:j + 5].sum()):.1f} dBFS', flush=True)
json.dump(dict(c04=c04, c08=c08, c68=c68, res=res), open(os.path.join(OUT, 'vco_step.json'), 'w'))
os.remove(pre + '.u64')
