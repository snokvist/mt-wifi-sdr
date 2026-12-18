# mt-wifi-sdr evidence (FINDINGS "TX"): what did a QPSK burst that doesn't decode send?   garbled.py OUTDIR BURST_INDEX...
# Level and spectrum, then where in the known pattern each short piece of the signal comes from.
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, evm, qpsk
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r')
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
def get(t, N): k = int(np.searchsorted(ix['t'], t)); x = np.asarray(w[k * nb:(k + N) * nb]); z = s12(x) + 1j * s12(x >> 12); return z - z.mean()
nom = 128e6 * 256 / round(128e6 * 256 / 5e6) * 2; f = rx + 22e3
ref = np.zeros(4 * qpsk.NS, complex); wv = qpsk.wave(); ref = np.repeat(wv, 2)[:4 * qpsk.NS]; RF = np.conj(np.fft.fft(ref / np.sqrt(np.mean(np.abs(ref) ** 2))))
print('pattern', qpsk.NS, 'symbols')
for i in map(int, sys.argv[2:]):
    c = B[i]; t0 = c['t1'] - c['us'] / 1e6; print(f"=== burst {i} {c['name']}: played {c['played']} in {c['us']} us, end {c['end']}")
    print('  level (dB) every 0.1 s: ' + ' '.join(f'{10*np.log10(np.mean(np.abs(get(t, 1))**2)):.1f}' for t in np.arange(t0 + 0.02, c['t1'], 0.1)))
    z = get(t0 + 0.3, 10); S = np.abs(np.fft.fft(z * np.hanning(len(z)))) ** 2; fr = np.fft.fftfreq(len(z), 1 / fs) - f
    print('  spectrum, 0.5 MHz steps from -3 to 3 MHz (dB): ' + ' '.join(f'{10*np.log10(S[(fr >= a) & (fr < a + 5e5)].mean()):.0f}' for a in np.arange(-3e6, 3e6, 5e5)))
    for t in (t0 + 0.0005, t0 + 0.3, t0 + 1.5):
        y = evm.prep(get(t, 6), fs, f, nom)
        for n in (1024, 128, 32):                                             # samples at 4 per symbol = 2 per sent sample
            L = []
            for k in range(0, min(len(y) - n, 400 * n), n):
                r = np.abs(np.fft.ifft(np.fft.fft(y[k:k + n], 4 * qpsk.NS) * RF)); j = int(np.argmax(r)); L.append((r[j] / np.sqrt(n * np.sum(np.abs(y[k:k + n]) ** 2)), (j - k) % (4 * qpsk.NS)))
            q = np.array([x[0] for x in L]); lag = np.array([x[1] for x in L]); st = np.flatnonzero(np.abs(np.diff(lag)) > 2)
            print(f'  t={t-t0:.4f}s, pieces of {n//2} sent samples: match median {np.median(q):.2f} (10/90 % {np.percentile(q,10):.2f}/{np.percentile(q,90):.2f}); source place (sent samples) first {(lag[:10]//2).tolist()}, changes in {len(st)} of {len(lag)-1} steps')
