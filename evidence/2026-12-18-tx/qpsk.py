# mt-wifi-sdr evidence (FINDINGS "TX"): QPSK to prove arbitrary I/Q. 2.5 Msym/s, RRC 0.25, 2 samples per symbol at 5 MS/s,
# a 12288-symbol random pattern (one 24576-sample data RAM ring) repeated; peak 512 around the null, I/Q pre-corrected.
#   qpsk.py gen OUT.npy SECS            ready DC words for mt_tone.py --play-npy --play-rate 5e6 --play-clock dram
#   qpsk.py ssb OUT.npy SECS F_HZ       a pre-corrected tone at the same rate
#   qpsk.py demod PREFIX T0 T1 XO_KHZ   u64 recording of wsdr_rxtest: per stretch a least-squares equaliser is trained on
#                                       the first half and the error (EVM) and bit errors are taken on the second
#   qpsk.py sim                         demodulator check on a simulated capture (known SNR)
import json, os, sys
import numpy as np
NS, FS = 12288, float(os.environ.get('QFS', 5e6)); SYM = FS / 2      # env QFS: other sample rates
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
def demod(z, fs, f0, rxoff):
    """z: contiguous complex samples; f0: carrier guess in Hz. Returns EVM (%), symbol errors, symbols."""
    n = len(z); z = z * np.exp(-2j * np.pi * f0 * np.arange(n) / fs)
    # band limit, then 4 samples per TRUE symbol: the player's period is rounded to 1/256 cycle of 128 MHz (5 MS/s is
    # really 4.99969, -61 ppm), and its crystal's offset shows in the carrier (RXOFF = nominal carrier in this recording)
    R = 4 * SYM; true = R * (128e6 * 256 / round(128e6 * 256 / FS)) / FS * (1 + (f0 - rxoff) / 5805e6)
    Z = np.fft.fft(z); k = np.fft.fftfreq(n, 1 / fs); Z[np.abs(k) > 0.76 * SYM] = 0; h = n // 2
    up = np.fft.ifft(np.concatenate([Z[:h], np.zeros(7 * n, complex), Z[h:]])) * 8      # 8 x fs, then linear: error < 0.1 %
    t = np.arange(int((n - 2) / fs * true)) / true * fs * 8; i = t.astype(int); y = up[i] + (up[i + 1] - up[i]) * (t - i)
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
    bad = (np.sign(e.real) != np.sign(t.real)) | (np.sign(e.imag) != np.sign(t.imag))
    return evm, int(bad.sum()), len(t), f0 + df, ((idx[half:][bad] - lag) // 4) % NS
if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'gen':
        n = int(FS * float(sys.argv[3])); np.save(sys.argv[2], np.resize(words(wave()), n))
    elif cmd == 'ssb':
        n = int(FS * float(sys.argv[3])); np.save(sys.argv[2], words(512 * np.exp(2j * np.pi * float(sys.argv[4]) * np.arange(n) / FS)))
    elif cmd == 'sim':
        tr = 128e6 * 256 / round(128e6 * 256 / FS) * (1 + 22e3 / 5805e6); n = 81920     # rounded period, +22 kHz crystal
        hi = np.arange(n * 8) / 160e6; x = wave()[(hi * tr).astype(int) % (2 * NS)].reshape(-1, 8).mean(1)   # hold, 160 -> 20 MS/s
        rng = np.random.default_rng(1); t = np.arange(len(x)) / 20e6
        for snr in (15, 25, 60):
            p = np.sqrt(np.mean(np.abs(x) ** 2) / 10 ** (snr / 10) * 8 / 2)  # SNR in 2.5 MHz of the 20 MHz
            z = x * np.exp(2j * np.pi * (5.022e6 * t) + 1j) + p * (rng.normal(size=len(x)) + 1j * rng.normal(size=len(x)))
            evm, err, k, f, _ = demod(z, 20e6, 5.020e6, 5.0e6)
            print(f'sim SNR {snr} dB: EVM {evm:.1f}% (expect ~{100 * 10 ** (-snr / 20):.1f}%), {err} of {k} symbols wrong, carrier {f / 1e3:.2f} kHz (5022)')
    else:
        pre, t0, t1, xo = sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
        m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
        idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
        w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(idx), len(w) // nb)
        s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
        N, res, pts = 10, [], []
        for st in np.linspace(t0, t1, 40, endpoint=False):
            k = int(np.searchsorted(idx['t'][:nk], st)); b = idx[k:k + N]
            if len(b) < N or np.any(np.diff(b['seq'].astype(np.int64)) != 1) or np.any(b['fl']) or abs((b['t'][-1] - b['t'][0]) * fs / nb / (N - 1) - 1) > 0.2:
                continue
            x = np.asarray(w[k * nb:(k + N) * nb]); z = s12(x) + 1j * s12(x >> 12)
            evm, err, n, f, pos = demod(z - z.mean(), fs, 5805e6 + xo * 1e3 - m['centre_hz'], 5805e6 - m['centre_hz'])
            res.append((evm, err, n, f)); pts.append(pos)
        if not res: sys.exit('no contiguous stretch')
        r = np.array(res)
        print(f'{len(r)} stretches of {N * nb / fs * 1e3:.1f} ms: EVM median {np.median(r[:, 0]):.1f}% ({-20 * np.log10(np.median(r[:, 0]) / 100):.1f} dB), '
              f'range {r[:, 0].min():.1f}-{r[:, 0].max():.1f}%; {int(r[:, 1].sum())} of {int(r[:, 2].sum())} symbols wrong, in {int(np.sum(r[:, 1] > 0))} stretches')
        # do the errors sit where the program starts a new block (every 4096 samples = 2048 symbols of the pattern)?
        pos = np.concatenate(pts) % 2048; h = np.bincount(pos.astype(int), minlength=2048); c = np.convolve(np.r_[h, h[:15]], np.ones(16, int), 'valid')
        if len(pos): print(f'   wrong symbols by place in the 2048-symbol block: {c.max()} of {len(pos)} within 16 symbols from {int(np.argmax(c))} (even spread: {len(pos) / 128:.1f})')
        json.dump(dict(evm=[round(x, 2) for x in r[:, 0]], wrong=int(r[:, 1].sum()), symbols=int(r[:, 2].sum())), open(pre + '-qpsk.json', 'w'))
