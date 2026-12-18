# mt-wifi-sdr evidence (FINDINGS "TX"). Fine spectrum of a kept tx_watch.py recording (KEEP=1): contiguous banks only
# aligned on the wanted line (the first offset) per FFT, so slow drift doesn't smear it
# (consecutive seq, flags 0, same gen, timestamps one bank apart; a gapped capture needs NFFT = one bank), stitched into NFFT-point Blackman-Harris FFTs (sidelobes ~-92 dB), averaged.
# Levels (dBc against the first offset) at kHz offsets from 5805 MHz + the receiver's crystal offset XO.
# usage: python3 -I fine_psd.py PREFIX T0 T1 XO_KHZ OFFSETS_KHZ [NFFT]   (T0/T1: unix seconds)
import json, sys
import numpy as np
pre, t0, t1, xo = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
offs = [float(x) for x in sys.argv[5].split(',')]
nfft = int(sys.argv[6]) if len(sys.argv) > 6 else 65536
m = json.load(open(pre + '.json')); nb = m['bank_samples']; fs = m['sample_rate']
idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(idx), len(w) // nb)
per = nfft // nb
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
k = np.searchsorted(idx['t'][:nk], t0); acc = 0; navg = 0; clip = 0; tot = 0; jref = None
n = np.arange(nfft); win = 0.35875 - 0.48829 * np.cos(2 * np.pi * n / nfft) + 0.14128 * np.cos(4 * np.pi * n / nfft) - 0.01168 * np.cos(6 * np.pi * n / nfft)
while k + per <= nk and idx['t'][k + per - 1] + nb / fs <= t1:
    blk = idx[k:k + per]
    dt = np.diff(blk['t']) * fs / nb                                   # 1.0 when the banks are back to back in time
    if (np.all(np.diff(blk['seq'].astype(np.int64)) == 1) and np.all(blk['fl'] == 0) and np.all(blk['gen'] == blk['gen'][0])
            and (per == 1 or np.all(np.abs(dt - 1) < 0.2))):
        x = np.asarray(w[k * nb:(k + per) * nb])
        i, q = s12(x), s12(x >> 12)
        clip += np.count_nonzero((np.abs(i) >= 2047) | (np.abs(q) >= 2047)); tot += len(x)
        Pi = np.abs(np.fft.fftshift(np.fft.fft((i + 1j * q) * win))) ** 2
        if jref is None:                                              # track the wanted line: align every FFT on it
            frk = (m['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) - 5805e6) / 1e3 - xo
            cand = np.flatnonzero(np.abs(frk - offs[0]) < 8)
        jk = cand[np.argmax(Pi[cand])]
        if jref is None:
            jref = jk
        acc = acc + np.roll(Pi, jref - jk)
        navg += 1
        k += per
    else:
        k += 1
if not navg:
    sys.exit('no contiguous run of banks in the window')
P = acc / navg / (win.sum() * 2048) ** 2
fr = (m['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) - 5805e6) / 1e3 - xo      # kHz from the carrier
# the first offset is the wanted line: find it within +-8 kHz (crystals drift), then measure the others relative to it
near = np.flatnonzero(np.abs(fr - offs[0]) < 8)
jw = near[np.argmax(P[near])]
shift = fr[jw] - offs[0]
lv = []
sp = 1 if nfft >= 65536 else 0
for o in offs:
    j = int(np.argmin(np.abs(fr - (o + shift))))
    jj = j - sp + int(np.argmax(P[j - sp:j + sp + 1]))
    lv.append((o, fr[jj], 10 * np.log10(P[jj])))
print(f'wanted line found {shift:+.2f} kHz from its nominal place')
ref = lv[0][2]
import os
if os.environ.get('SHAPE'):                                           # the aligned spectrum around the line, 1 kHz steps
    rel = fr - fr[jw]
    rows = []
    for c in np.arange(-50, 50.5, 1.0):
        sel = np.flatnonzero(np.abs(rel - c) < 0.5)
        if len(sel):
            rows.append(f'{c:+.0f}:{10 * np.log10(P[sel].max()) - 10 * np.log10(P[jw]):.0f}')
    print('shape (kHz from the line: dBc, max per kHz): ' + ' '.join(rows))
    pk = [j for j in range(2, len(P) - 2) if abs(rel[j]) < 60 and abs(rel[j]) > 1.5 and P[j] == P[j - 2:j + 3].max()
          and P[j] > 4 * np.median(P[max(0, j - 40):j + 40])]
    print('discrete lines > 6 dB over their +-12 kHz median: ' + ', '.join(f'{rel[j]:+.2f} kHz {10*np.log10(P[j]/P[jw]):.1f} dBc' for j in pk))
if os.environ.get('TOP'):                                             # strongest lines within +-1.2 MHz of the carrier
    rel = fr - fr[jw]
    sel = np.flatnonzero((np.abs(fr) < 1200) & (np.abs(rel) > 3))
    pk = [j for j in sel if P[j] == P[j - 3:j + 4].max()]
    pk.sort(key=lambda j: -P[j])
    print('strongest lines (kHz from the carrier: dBc): ' + ', '.join(f'{fr[j]:+.1f}: {10*np.log10(P[j]/P[jw]):.1f}' for j in pk[:int(os.environ['TOP'])]))
print(f'{navg} FFTs of {nfft} ({fs / nfft:.0f} Hz bins), clipped {clip / max(tot, 1) * 100:.3f}%, floor median {10 * np.log10(np.median(P)):.1f} dBFS')
print('  ' + '; '.join(f'{o:+g} kHz ({f:+.2f}): {v:.1f} dBFS {v - ref:+.1f} dBc' for o, f, v in lv))
