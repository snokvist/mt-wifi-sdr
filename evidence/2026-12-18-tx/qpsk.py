# mt-wifi-sdr evidence (FINDINGS "TX"): QPSK to prove arbitrary I/Q. 2.5 Msym/s, RRC 0.25, 2 samples per symbol at 5 MS/s,
# a 12288-symbol random pattern (one 24576-sample data RAM ring) repeated; peak 512 around the null, I/Q pre-corrected.
#   qpsk.py gen OUT.npy SECS            ready DC words for mt_tone.py --play-npy --play-rate 5e6 --play-clock dram
#   qpsk.py ssb OUT.npy SECS F_HZ       a pre-corrected tone at the same rate
#   qpsk.py demod PREFIX T0 T1 XO_KHZ   u64 recording of wsdr_rxtest: per stretch a least-squares equaliser is trained on
#                                       the first half and the error (EVM) and bit errors are taken on the second
#   qpsk.py sim                         demodulator check on a simulated capture (known SNR)
import json, sys
import numpy as np
NS, FS, SYM = 12288, 5e6, 2.5e6
syms = (lambda b: ((2 * b[0] - 1) + 1j * (2 * b[1] - 1)) / np.sqrt(2))(np.random.default_rng(7922).integers(0, 2, (2, NS)))
def wave():
    f = np.fft.fftfreq(2 * NS, 1 / FS); a = np.abs(f); r = 0.25
    H = np.where(a <= SYM / 2 * (1 - r), 1.0, np.where(a >= SYM / 2 * (1 + r), 0.0,
                 np.sqrt(0.5 * (1 + np.cos(np.pi / (r * SYM) * (a - SYM / 2 * (1 - r)))))))
    up = np.zeros(2 * NS, complex); up[::2] = syms
    x = np.fft.ifft(np.fft.fft(up) * H)
    return x / np.abs(x).max() * 512
def words(x):
    i = np.round(-1024 + x.real).astype(np.int64); q = np.round(-2 + 0.96 * x.imag + 0.01 * x.real).astype(np.int64)
    assert max(np.abs(i).max(), np.abs(q).max()) <= 2047
    return ((i & 0xfff) | (q & 0xfff) << 16).astype('<u4')
def demod(z, fs, f0, label):
    """z: contiguous complex samples; f0: carrier guess in Hz. Returns EVM (%), symbol errors, symbols."""
    n = len(z); z = z * np.exp(-2j * np.pi * f0 * np.arange(n) / fs)
    # band limit and resample to 4 samples per symbol by FFT (10 MS/s)
    R = 4 * SYM; m = int(n * R / fs); Z = np.fft.fft(z); k = np.fft.fftfreq(n, 1 / fs)
    Z[np.abs(k) > 1.9e6] = 0; h = min(m, n) // 2
    y = np.fft.ifft(np.concatenate([Z[:h], np.zeros(m - 2 * h), Z[-h:]])) * m / n
    # residual carrier from the 4th power line, then the pattern's phase by circular correlation
    w = np.hanning(len(y)); P = np.abs(np.fft.fft(y ** 4 * w, 4 * len(y))); fr = np.fft.fftfreq(4 * len(y), 1 / R)
    ok = np.abs(fr) < 60e3; df = fr[ok][np.argmax(P[ok])] / 4
    y = y * np.exp(-2j * np.pi * df * np.arange(len(y)) / R)
    ref = np.zeros(4 * NS, complex); ref[::4] = syms
    seg = y[:4 * NS]; c = np.abs(np.fft.ifft(np.fft.fft(seg, 4 * NS) * np.conj(np.fft.fft(ref))))
    lag = int(np.argmax(c))
    L = 24; idx = np.arange((-lag) % 4 * 0 + lag % 4 + 4 * 8, len(y) - 4 * 8, 4)
    s = syms[((idx - lag) // 4) % NS]
    A = np.stack([y[idx + d] for d in range(-L // 2, L // 2 + 1)], 1)
    half = len(idx) // 2
    g, *_ = np.linalg.lstsq(A[:half], s[:half], rcond=None); e = A[half:] @ g
    # slow phase drift (two free-running crystals): decision-free tracking over 128 known symbols
    t = s[half:]; ph = np.convolve(e * np.conj(t), np.ones(128) / 128, 'same'); e = e * np.exp(-1j * np.angle(ph))
    evm = np.sqrt(np.mean(np.abs(e - t) ** 2)) * 100
    err = int(np.sum((np.sign(e.real) != np.sign(t.real)) | (np.sign(e.imag) != np.sign(t.imag))))
    return evm, err, len(t), f0 + df, e
if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'gen':
        n = int(FS * float(sys.argv[3])); np.save(sys.argv[2], np.resize(words(wave()), n))
    elif cmd == 'ssb':
        n = int(FS * float(sys.argv[3])); np.save(sys.argv[2], words(512 * np.exp(2j * np.pi * float(sys.argv[4]) * np.arange(n) / FS)))
    elif cmd == 'sim':
        x = np.repeat(np.tile(wave(), 3), 4)[5000:5000 + 163840]             # zero-order hold at 20 MS/s, like the DC word
        rng = np.random.default_rng(1); t = np.arange(len(x)) / 20e6
        for snr in (15, 25, 60):
            p = np.sqrt(np.mean(np.abs(x) ** 2) / 10 ** (snr / 10) * 8 / 2)  # SNR in 2.5 MHz of the 20 MHz
            z = x * np.exp(2j * np.pi * (5.022e6 * t) + 1j) + p * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))
            evm, err, k, f, _ = demod(z, 20e6, 5.020e6, '')
            print(f'sim SNR {snr} dB: EVM {evm:.1f}% (expect ~{100 * 10 ** (-snr / 20):.1f}%), {err} of {k} symbols wrong, carrier {f / 1e3:.2f} kHz (5022)')
    else:
        pre, t0, t1, xo = sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
        m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
        idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
        w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(idx), len(w) // nb)
        s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
        N, res, pts = 20, [], []
        for st in np.linspace(t0, t1, 40, endpoint=False):
            k = int(np.searchsorted(idx['t'][:nk], st)); b = idx[k:k + N]
            if len(b) < N or np.any(np.diff(b['seq'].astype(np.int64)) != 1) or np.any(b['fl']) or np.any(np.abs(np.diff(b['t']) * fs / nb - 1) > 0.3):
                continue
            x = np.asarray(w[k * nb:(k + N) * nb]); z = s12(x) + 1j * s12(x >> 12)
            evm, err, n, f, e = demod(z - z.mean(), fs, 5805e6 + xo * 1e3 - m['centre_hz'], '')
            res.append((evm, err, n, f)); pts.append(e[:200])
        if not res: sys.exit('no contiguous stretch')
        r = np.array(res)
        print(f'{len(r)} stretches of {N * nb / fs * 1e3:.1f} ms: EVM median {np.median(r[:, 0]):.1f}% ({-20 * np.log10(np.median(r[:, 0]) / 100):.1f} dB), '
              f'range {r[:, 0].min():.1f}-{r[:, 0].max():.1f}%; {int(r[:, 1].sum())} of {int(r[:, 2].sum())} symbols wrong')
        json.dump(dict(evm=[round(x, 2) for x in r[:, 0]], wrong=int(r[:, 1].sum()), symbols=int(r[:, 2].sum())), open(pre + '-qpsk.json', 'w'))
