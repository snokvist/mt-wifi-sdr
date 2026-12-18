# mt-wifi-sdr evidence (FINDINGS "TX"). I/Q correction and carrier-null sweep inside one host-fed burst (debugfs play):
# an SSB tone at +F, SEG s per setting, Q' = (1 + alpha) Q + beta I around the null (I0 + dI, Q0 + dQ). The RTL8812BU on
# bus 8 (receive only, 5800 MHz, gain 0) gives wanted / image / carrier per segment. Owner OK 2026-12-18 (5805 MHz, <= 8 s).
# usage: sudo python3 -I iq_sweep.py RXTEST OUTDIR SETTINGS   SETTINGS: "alpha,beta,dI,dQ;..." (at most 8 s of segments)
import json, os, subprocess, sys, time
import numpy as np
RXT, OUT, SET = sys.argv[1], sys.argv[2], sys.argv[3]
HERE = os.path.dirname(os.path.abspath(__file__))
F, FS, SEG, AMP, I0, Q0, XO = 100e3, 1e6, 0.3, 512, -1024, 0, 22e3       # XO: bus 8's crystal offset
sets = [tuple(map(float, x.split(','))) for x in SET.split(';')]
n = int(FS * SEG); t = np.arange(n) / FS
c, s_ = AMP * np.cos(2 * np.pi * F * t), AMP * np.sin(2 * np.pi * F * t)
words = []
for al, be, dI, dQ in sets:
    i = np.round(I0 + dI + c).astype(np.int64)
    q = np.round(Q0 + dQ + (1 + al) * s_ + be * c).astype(np.int64)
    assert max(np.abs(i).max(), np.abs(q).max()) <= 2047
    words.append((i & 0xfff) | (q & 0xfff) << 16)
words = np.concatenate(words).astype('<u4')
hold = len(words) / FS
assert hold <= 8
np.save(os.path.join(OUT, 'sweep.npy'), words)
pre = os.path.join(OUT, 'sweep')
rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800e6', '--rate', '2', '--gain', '0',
                       '--seconds', f'{hold + 9:.0f}', '--rec', pre, '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(4)
tone = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'mt_tone.py'), '--hold', f'{hold:.3f}', '--dc', f'{I0},{Q0}',
                       '--play', 'x', '--play-npy', os.path.join(OUT, 'sweep.npy')], capture_output=True, text=True, timeout=60)
print('\n'.join(l for l in tone.stdout.splitlines() if 'play' in l or 'restored' in l), tone.stderr[-300:], flush=True)
t_play = float([l for l in tone.stdout.splitlines() if 'play start' in l][0].split()[0])
rx.wait(timeout=60)
m = json.load(open(pre + '.json')); nb = m['bank_samples']; fs = m['sample_rate']
idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
w = np.fromfile(pre + '.u64', '<u8'); nk = min(len(idx), len(w) // nb); w = w[:nk * nb].reshape(nk, nb); idx = idx[:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
fr = m['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nb, 1 / fs))
win = np.hanning(nb)
lvl = lambda P, f: 10 * np.log10(P[int(np.argmin(np.abs(fr - f))) - 3:int(np.argmin(np.abs(fr - f))) + 4].max())
rows = []
for k, st in enumerate(sets):
    a, b = t_play + k * SEG + 0.06, t_play + (k + 1) * SEG - 0.04
    sel = np.flatnonzero((idx['t'] >= a) & (idx['t'] + nb / fs <= b) & ((idx['fl'] & 1) == 0))[:200]
    x = np.stack([s12(w[j]) + 1j * s12(w[j] >> 12) for j in sel]) * win
    P = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, axis=0) / (win.sum() * 2048) ** 2
    fc = 5805e6 + XO
    wa, im, ca = lvl(P, fc + F), lvl(P, fc - F), lvl(P, fc)
    rows.append(dict(alpha=st[0], beta=st[1], dI=st[2], dQ=st[3], wanted=round(wa, 1), image=round(im - wa, 1), carrier=round(ca - wa, 1)))
    print(f'alpha {st[0]:+.3f} beta {st[1]:+.3f} dI {st[2]:+4.0f} dQ {st[3]:+4.0f}: wanted {wa:6.1f} dBFS, image {im - wa:6.1f} dBc, '
          f'carrier {ca - wa:6.1f} dBc ({len(sel)} banks)', flush=True)
json.dump(rows, open(os.path.join(OUT, 'iq_sweep.json'), 'w'), indent=1)
os.remove(pre + '.u64')
