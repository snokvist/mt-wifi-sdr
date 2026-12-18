# mt-wifi-sdr evidence (FINDINGS "TX"). What holds TX on after a tone? SDR mode at 5805 MHz: snapshot the clean state
# (A-die both ports, PHY ranges), one 1 s mt_tone.py burst (its own restore), snapshot again, then write the clean
# values back one group of differing registers at a time, DWELL s apart, while the RTL8812BU on bus 8 (receive only,
# 5800 MHz, gain 0) watches the leftover carrier near 5805. Owner OK 2026-12-18 for the leftover carrier (~20-30 s at
# 5805). Ends with the state as it is: run sdr-down.sh next.
# usage: sudo python3 -I leak_bisect.py RXTEST OUTDIR [GROUPS: p<page> per PHY page (default all, tone block first),
#   rf, rest, or the A-die groups tx,gain,56c,bb0,d60,fa8]
import fcntl, json, os, struct, subprocess, sys, time
import numpy as np
RXT, OUT = sys.argv[1:3]
HERE = os.path.dirname(os.path.abspath(__file__))
RF, PHY, DWELL = '/sys/kernel/debug/mt7921_sdr/rf', '/sys/kernel/debug/mt7921_sdr/phy', 1.5
# whole 4 KB PHY pages: the ones read before through the vendor firmware (evidence/2026-12-17-5ghz/phy-scan) and the
# pages around the tone registers
PAGES = [0x8308f, 0x8309f, 0x83080, 0x83081, 0x83090, 0x83091, 0x8300c, 0x8300d, 0x8301c, 0x8301d, 0x830ac, 0x830ad,
         0x8308a, 0x8308b, 0x830a0, 0x830a1, 0x830a2, 0x830a3, 0x83000, 0x83010]
PHY_RANGES = [(pg << 12, 1024) for pg in PAGES]
GROUPS = {'tx': ('rf', 0x5ec, 0x62c), 'phy': ('phy', 0, 0xffffffff), 'gain': ('rf', 0x160, 0x268),
          '56c': ('rf', 0x56c, 0x584), 'bb0': ('rf', 0xbb0, 0xbf8), 'd60': ('rf', 0xd60, 0xdf4), 'fa8': ('rf', 0xfa8, 0xfd4),
          'rest': ('any', 0, 0xffffffff)}
ORDER = (sys.argv[3] if len(sys.argv) > 3 else ','.join(f'p{pg:x}' for pg in PAGES) + ',rf,rest').split(',')
GROUPS.update({f'p{pg:x}': ('phy', pg << 12, (pg << 12) + 0xffc) for pg in PAGES})
GROUPS['rf'] = ('rf', 0, 0xffc)


def rfrd(p, r):
    with open(RF, 'w') as f: f.write(f'{p} {r:x}')
    return int(open(RF).read().split()[1], 16)


def phyrd(a):
    with open(PHY, 'w') as f: f.write(f'{a:x} 0 0')
    return int(open(PHY).read().split()[1], 16)


def snap():
    s = {('rf', p, r): rfrd(p, r) for p in (0, 1) for r in range(0, 0x1000, 4)}
    s.update({('phy', 0, b + 4 * i): phyrd(b + 4 * i) for b, n in PHY_RANGES for i in range(n)})
    return s


def put(k, v):
    kind, p, r = k
    if kind == 'rf':
        with open(RF, 'w') as f: f.write(f'{p} {r:x} {v:x}')
    else:
        with open(PHY, 'w') as f: f.write(f'{r:x} ffffffff {v:x}')


fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0)); fcntl.ioctl(fd, 0x40085301, struct.pack('<II', 40, 5805)); fcntl.ioctl(fd, 0x5302)
while os.read(fd, 4 << 20): pass
os.close(fd)
t0 = time.time(); clean = snap(); print(f'snapshot: {len(clean)} registers in {time.time() - t0:.2f} s', flush=True)
pre = os.path.join(OUT, 'bisect')
secs = 4 + 1.5 + 1 + 4 + DWELL * len(ORDER) + 3
rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800e6', '--rate', '2', '--gain', '0',
                       '--seconds', f'{secs:.0f}', '--rec', pre, '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(4.0)
marks = [('clean', time.time())]
time.sleep(1.5)
tone = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'mt_tone.py'), '--hold', '1'], capture_output=True, text=True, timeout=30)
print('\n'.join(l for l in tone.stdout.splitlines() if 'tone on' in l or 'restored' in l), flush=True)
marks.append(('after tone', time.time()))
after = snap()
diff = {k: (clean[k], after[k]) for k in clean if clean[k] != after[k]}
print(f'{len(diff)} registers differ after the tone', flush=True)
time.sleep(max(0.0, DWELL - 0.5))
done = set()
for g in ORDER:
    kind, lo, hi = GROUPS[g]
    ks = [k for k in diff if k not in done and (kind == 'any' or (k[0] == kind and lo <= k[2] <= hi))]
    for k in ks:
        put(k, clean[k])
    done.update(ks)
    marks.append((f'{g} ({len(ks)})', time.time()))
    print(f'{time.time():.3f} wrote back {g}: {len(ks)} registers', flush=True)
    time.sleep(DWELL)
final = snap()
still = {k: (clean[k], final[k]) for k in diff if final[k] != clean[k]}
rx.wait(timeout=90)
m = json.load(open(pre + '.json')); nb = m['bank_samples']; fs = m['sample_rate']
idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
w = np.fromfile(pre + '.u64', '<u8'); nk = min(len(idx), len(w) // nb); w = w[:nk * nb].reshape(nk, nb); idx = idx[:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
fr = (m['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nb, 1 / fs))) / 1e6
keep = np.abs(fr - 5805) < 0.3
rows = []
for name, t in marks:
    sel = np.flatnonzero((idx['t'] >= t + 0.3) & (idx['t'] < t + 1.4) & ((idx['fl'] & 1) == 0))[:80]
    if not len(sel):
        print(f'{name}: no banks'); continue
    x = np.stack([s12(w[k]) + 1j * s12(w[k] >> 12) for k in sel]) * np.hanning(nb)
    P = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, axis=0) / (np.hanning(nb).sum() * 2048) ** 2
    j = np.flatnonzero(keep)[np.argmax(P[keep])]
    lvl = float(10 * np.log10(P[j - 4:j + 5].sum()))
    rows.append((name, round(float((fr[j] - 5805) * 1e3)), round(lvl, 1)))
    print(f'{name:16s}: strongest near 5805 {(fr[j] - 5805) * 1e3:+5.0f} kHz {lvl:6.1f} dBFS', flush=True)
hx = lambda k: f'{k[0]} {k[1]} {k[2]:03x}' if k[0] == 'rf' else f'phy {k[2]:08x}'
json.dump(dict(rows=rows, diff={hx(k): [f'{a:08x}', f'{b:08x}'] for k, (a, b) in diff.items()},
               not_kept={hx(k): [f'{a:08x}', f'{b:08x}'] for k, (a, b) in still.items()}),
          open(os.path.join(OUT, 'leak_bisect.json'), 'w'), indent=1)
print(f'{len(still)} written-back registers read different again at the end: ' + ' '.join(hx(k) for k in list(still)[:20]))
os.remove(pre + '.u64')
