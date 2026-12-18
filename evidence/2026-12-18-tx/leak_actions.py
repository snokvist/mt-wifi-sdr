# mt-wifi-sdr evidence (FINDINGS "TX"). After one 1 s mt_tone.py burst (its restore leaves a weak carrier on), try
# candidate "TX off" actions one at a time, DWELL s apart, while the RTL8812BU on bus 8 (receive only, 5800 MHz, gain 0)
# watches the carrier near 5805. Owner OK 2026-12-18. Ends with the state as it is: run sdr-down.sh next.
# usage: sudo python3 -I leak_actions.py RXTEST OUTDIR [ACTIONS, default all in order]
import fcntl, json, os, struct, subprocess, sys, time
import numpy as np
RXT, OUT = sys.argv[1:3]
HERE = os.path.dirname(os.path.abspath(__file__))
PHY, DWELL = '/sys/kernel/debug/mt7921_sdr/phy', 1.5


def phyrd(a):
    with open(PHY, 'w') as f: f.write(f'{a:x} 0 0')
    return int(open(PHY).read().split()[1], 16)


def phywr(a, clear, set_):
    with open(PHY, 'w') as f: f.write(f'{a:x} {clear:x} {set_:x}')


def startstop():
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
    fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0)); fcntl.ioctl(fd, 0x40085301, struct.pack('<II', 40, 5805)); fcntl.ioctl(fd, 0x5302)
    while os.read(fd, 4 << 20): pass
    os.close(fd)


startstop()
R = {a: phyrd(a) for a in (0x83080014, 0x83090014, 0x83080004, 0x83080008, 0x83090004, 0x83090008, 0x8300d008, 0x8301d008,
                          0x8300c000, 0x8301c000, 0x8308fc00, 0x8308fc20)}
print('before: ' + ' '.join(f'{a:08x}={v:08x}' for a, v in R.items()), flush=True)
ALL = '0x0000ffff'
ACTIONS = {
    # mt7921-re: the vendor stop (FUN_969126) leaves these, then our own values again
    'vendor-stop': [(0x83080004, 0xffffffff, 0), (0x83080008, 0xffffffff, 0), (0x83090004, 0xffffffff, 0), (0x83090008, 0xffffffff, 0),
                    (0x8300d008, 0xffff, 0x1d00), (0x8301d008, 0xffff, 0x1d00), (0x8300c000, 0xffffffff, 0x802741a0),
                    (0x8301c000, 0xffffffff, 0x802741a0)],
    'ours-again': [(a, 0xffffffff, R[a]) for a in (0x83080004, 0x83080008, 0x83090004, 0x83090008, 0x8300d008, 0x8301d008,
                                                   0x8300c000, 0x8301c000)],
    # the tone block on without GO, then off; the tone path enable pulsed
    'fc00-onoff': [(0x8308fc00, 0xffffffff, 0x80000000), (0x8308fc00, 0xffffffff, 0), (0x8308fc20, 0, 1), (0x8308fc20, 1, 0)],
    # RST_CTRL as mt7921-re's ContiTx stop writes it, then the value from before
    'rst0': [(0x83080014, 0xffffffff, 0x38048), (0x83080014, 0xffffffff, R[0x83080014])],
    'rst1': [(0x83090014, 0xffffffff, 0x38048), (0x83090014, 0xffffffff, R[0x83090014])],
    'startstop': 'startstop',
}
ORDER = (sys.argv[3] if len(sys.argv) > 3 else ','.join(ACTIONS)).split(',')
pre = os.path.join(OUT, 'actions')
secs = 4 + 1.5 + 1 + 2 + DWELL * len(ORDER) + 3
rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800e6', '--rate', '2', '--gain', '0',
                       '--seconds', f'{secs:.0f}', '--rec', pre, '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(4.0)
marks = [('clean', time.time())]
time.sleep(1.5)
tone = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'mt_tone.py'), '--hold', '1'], capture_output=True, text=True, timeout=30)
print('\n'.join(l for l in tone.stdout.splitlines() if 'tone on' in l or 'restored' in l), flush=True)
marks.append(('after tone', time.time()))
time.sleep(DWELL)
for name in ORDER:
    act = ACTIONS[name]
    if act == 'startstop':
        startstop()
    else:
        for a, c, s in act:
            phywr(a, c, s)
    marks.append((name, time.time()))
    print(f'{time.time():.3f} {name}', flush=True)
    time.sleep(DWELL)
print('after: ' + ' '.join(f'{a:08x}={phyrd(a):08x}' for a in R), flush=True)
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
    print(f'{name:12s}: strongest near 5805 {(fr[j] - 5805) * 1e3:+5.0f} kHz {lvl:6.1f} dBFS', flush=True)
json.dump(dict(before={f'{a:08x}': f'{v:08x}' for a, v in R.items()}, rows=rows), open(os.path.join(OUT, 'leak_actions.json'), 'w'), indent=1)
os.remove(pre + '.u64')
