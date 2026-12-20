# mt-wifi-sdr: link benchmark for the TX path. Numbered frames that carry everything needed to check them, so a recording alone
# gives signal quality, bit errors per modulation and lost frames.
#   bench.py gen OUT.npy SECS [RATE]   ready DC words for mt_tone.py --play-npy / air_sweep.py npy=OUT.npy
#   bench.py gen OUT.cs16 SECS [RATE]  int16 I/Q for tools/sdr_tx.py / air_sweep.py tx=OUT.cs16
#   bench.py eval OUTDIR [JSON]        every bench burst of an air_sweep.py recording (bus 8: needs a gapless receiver)
#   bench.py sim                       the receiver against theory: known noise, and a 20 us dropout every 65536 samples
# Frame: 5000 symbols at RATE/2 (RRC 0.25; 10000 samples, 2 ms at 5 MS/s) = 256 QPSK preamble, 64 BPSK header (frame number + CRC,
# twice), 156 groups of 1 pilot + 29 data symbols that take turns in QPSK, 16-, 64- and 256-QAM at equal mean power, so all four
# see the same channel. Data is random, seeded by the frame number. The receiver trains its equaliser on preamble, header and
# pilots and follows phase and level over 7 pilots (84 us) only: an ordinary receiver, ~1 dB short of an ideal one.
import json, os, sys, zlib
import numpy as np
from scipy.signal import oaconvolve
N, PRE, HDR, G, MODS, NULL = 5000, 256, 64, 30, (4, 16, 64, 256), 65536
PIL = np.arange(PRE + HDR, N, G); grp = (np.arange(N) - PRE - HDR) // G; isd = (np.arange(N) >= PRE + HDR) & ((np.arange(N) - PRE - HDR) % G > 0)
POS = [np.flatnonzero(isd & (grp % 4 == k)) for k in range(4)]; DATA = np.flatnonzero(isd)
_q = np.random.default_rng(7922).integers(0, 2, (2, N)) * 2 - 1; KNOWN = (_q[0] + 1j * _q[1]) / np.sqrt(2)
gray = lambda i: i ^ (i >> 1); ONES = np.array([bin(i).count('1') for i in range(256)]); side = lambda M: int(round(np.sqrt(M)))
norm = lambda M: np.sqrt(2 * (M - 1) / 3); true = lambda r: 128e6 * 256 / round(128e6 * 256 / r)
def hbits(n): w = n << 16 | zlib.crc32(n.to_bytes(2, 'big')) & 0xffff; return np.tile([w >> i & 1 for i in range(31, -1, -1)], 2)
def frame(n):
    s = KNOWN.copy(); s[PRE:PRE + HDR] = hbits(n) * 2.0 - 1; r = np.random.default_rng([7922, n]); ix = []
    for M, p in zip(MODS, POS): i = r.integers(0, side(M), (2, len(p))); ix.append(i); a = 2 * i - (side(M) - 1); s[p] = (a[0] + 1j * a[1]) / norm(M)
    return s, ix
def rrc(sps, r=0.25, span=16):
    t = np.arange(-span * sps, span * sps + 1) / sps + 1e-9
    h = (np.sin(np.pi * t * (1 - r)) + 4 * r * t * np.cos(np.pi * t * (1 + r))) / (np.pi * t * (1 - (4 * r * t) ** 2)); return h / np.sqrt(np.sum(h ** 2))
def wave(nf):
    up = np.zeros(nf * N * 2, complex); up[::2] = np.concatenate([frame(n)[0] for n in range(nf)]); x = oaconvolve(up, rrc(2), 'same')
    x *= 512 / 10 ** (8.5 / 20) / np.sqrt(np.mean(np.abs(x) ** 2)); return x * np.minimum(1, 512 / np.maximum(np.abs(x), 1e-9))    # peak 512, rarely clipped
def resample(z, fs, f, r):
    """carrier f to 0, band limit, r samples/s: twice the rate by FFT, then cubic"""
    n = len(z) & ~1; Z = np.fft.fft(z[:n] * np.exp(-2j * np.pi * f * np.arange(n) / fs)); Z[np.abs(np.fft.fftfreq(n, 1 / fs)) > 0.19 * r] = 0
    u = np.fft.ifft(np.concatenate([Z[:n // 2], np.zeros(n, complex), Z[n // 2:]])) * 2; t = np.arange(int((2 * n - 8) / (2 * fs) * r)) / r * 2 * fs + 2; i = t.astype(int); m = t - i
    a, b, c, d = u[i - 1], u[i], u[i + 1], u[i + 2]; return b + m * ((c - a) / 2 + m * (a - 2.5 * b + 2 * c - d / 2 + m * ((d - a) / 2 + 1.5 * (b - c))))
_p = np.zeros(4 * PRE + 128, complex); _p[64:64 + 4 * PRE:4] = KNOWN[:PRE]; TPL = np.convolve(_p, rrc(4), 'same')       # symbol 0 at 64
def find(y, df, r4):
    """normalised preamble correlation (0..1) by the sample of symbol 0"""
    T = TPL * np.exp(2j * np.pi * df * np.arange(len(TPL)) / r4); n = len(y); c = np.fft.ifft(np.fft.fft(y) * np.conj(np.fft.fft(T, n)))
    e = np.cumsum(np.r_[0, np.abs(y) ** 2]); k = n - len(T); return np.r_[np.zeros(64), np.abs(c[:k]) ** 2 / ((e[len(T):len(T) + k] - e[:k]) * np.sum(np.abs(T) ** 2) + 1e-9)], c[:k]
OFF = np.arange(-20, 21, 2)
def demod(y, p):
    A = y[p + 4 * np.arange(N)[:, None] + OFF]; s = KNOWN.copy(); g = np.linalg.lstsq(A[:PRE], s[:PRE], rcond=None)[0]; kn = np.r_[np.arange(PRE), PIL]; n = None
    at = np.r_[np.arange(16, PRE, 32), PIL]                                  # where phase and level are known: preamble pieces, pilots
    for it in range(3):
        e = A @ g; c = e * np.conj(s); k = np.r_[c[:PRE].reshape(-1, 32).mean(1), c[PIL]]; k = np.convolve(np.pad(k, 3, 'edge'), np.ones(7) / 7, 'valid')
        t = np.interp(np.arange(N), at, k.real) + 1j * np.interp(np.arange(N), at, k.imag); e = e / t
        if n is None:
            h = e[PRE:PRE + HDR].real; b = (h[:32] + h[32:] > 0).astype(int); w = int(''.join(map(str, b)), 2); n = w >> 16
            if zlib.crc32(n.to_bytes(2, 'big')) & 0xffff != w & 0xffff: return None
            s, ix = frame(n); kn = np.r_[np.arange(PRE + HDR), PIL]
        if it < 2: g = np.linalg.lstsq((A / t[:, None])[kn], s[kn], rcond=None)[0]
    bad = np.zeros(N, int)
    for M, q, i in zip(MODS, POS, ix):
        v = e[q] * norm(M); got = np.clip(np.round((np.stack([v.real, v.imag]) + side(M) - 1) / 2), 0, side(M) - 1).astype(int); bad[q] = ONES[gray(got) ^ gray(i)].sum(0)
    return dict(n=n, err=(e - s).astype(np.complex64), bad=bad, lev=float(np.sqrt(np.mean(np.abs(y[p:p + 4 * N]) ** 2))))
def rx(z, fs, fc, rate, f=None, rf=5805e6):
    """z: contiguous samples, fc: nominal carrier in them, rf: on air (both clocks' error follows from it). Returns frames, whole frame slots in z, carrier (Hz)"""
    r0 = true(rate) * 2
    if f is None:
        y = resample(z[:int(fs * 3.2 * N / r0 * 4)], fs, fc, r0); f = fc + max(np.arange(-80e3, 80.1e3, 3e3), key=lambda d: find(y, d, r0)[0].max())
    for _ in range(2):
        r4 = r0 * (1 + (f - fc) / rf); y = resample(z, fs, f, r4); c, raw = find(y, 0, r4); L = 4 * N
        m = c[:len(c) // L * L].reshape(-1, L); p0 = int(np.argmax(np.median(m, 0) if len(m) > 2 else m.max(0))); P = []
        for p in range(p0 if p0 > 24 else p0 + L, len(y) - L - 24, L): w = c[p - 4:p + 5]; P.append((p - 4 + int(np.argmax(w)), float(w.max()) if len(w) else 0))
        ok = [p for p, v in P if v > 0.25]
        if not ok: return [], len(P), f
        h = [(lambda q: np.vdot(q[:512], q[512:]))(y[p:p + 1024] * np.conj(TPL[64:64 + 1024])) for p in ok]; f += np.angle(np.sum(h)) / 2 / np.pi / 512 * r4
        c2 = np.array([raw[p - 64] for p in ok]); d = np.diff(ok); u = (abs(d - L) < 8)
    return [x for x in (demod(y, p) for p in ok) if x], len(P), f
def report(name, F, slots, f, rate):
    F = list({x['n']: x for x in F}.values())
    if len(F) < 3: print(f'{name}: {len(F)} frames of {slots}: no usable signal'); return dict(name=name, frames=len(F), slots=slots)
    E = np.stack([x['err'] for x in F]); B = np.stack([x['bad'] for x in F]); n = np.array([x['n'] for x in F]); q = np.mean(np.abs(E[:, DATA]) ** 2, 1); db = -10 * np.log10(q)
    cyc = ((n[:, None] * 2 * N + 2 * np.arange(N)) % NULL) // 64; pw = np.abs(E) ** 2; b = np.bincount(cyc[:, DATA].ravel(), pw[:, DATA].ravel(), NULL // 64) / np.maximum(1, np.bincount(cyc[:, DATA].ravel(), minlength=NULL // 64))
    med = np.median(b); hot = b > 4 * med; S = np.mean(np.abs(np.fft.fft(E[:, PRE + HDR:].reshape(len(E), -1, 120) * np.hanning(120), axis=-1)) ** 2, (0, 1)); S = np.fft.fftshift(S).reshape(8, -1).mean(1)
    wr = [B[:, p].sum() / (len(F) * len(p) * np.log2(M)) for M, p in zip(MODS, POS)]; clean = [np.mean(B[:, p].sum(1) == 0) for p in POS]; okm = [M for M, w in zip(MODS, wr) if w < 3.8e-3]; net = np.log2(max(okm)) * rate / 2e6 if okm else 0
    inhot = B[np.arange(len(F))[:, None], np.arange(N)][hot[cyc]].sum() / max(1, B.sum())
    o = dict(name=name, frames=len(F), slots=slots, snr=-10 * np.log10(q.mean()), snr_med=float(np.median(db)), p5=float(np.percentile(db, 5)), p95=float(np.percentile(db, 95)), steady=-10 * np.log10(med), ber=[float(w) for w in wr], clean=[float(c) for c in clean], carrier=f)
    print(f"{name}: {len(F)} of {slots} frames; SNR {o['snr_med']:.1f} dB (5-95 %: {o['p5']:.1f}-{o['p95']:.1f}); bit errors " + ', '.join(f'{M}: {w:.1e}' if w else f'{M}: 0' for M, w in zip(MODS, wr))
          + '; frames without one ' + '/'.join(f'{c * 100:.0f}' for c in clean) + f' %; {net:.1f} Mbit/s raw at < 3.8e-3\n'
          + f"     carrier {f / 1e3:+.1f} kHz; over the {NULL}-sample re-arm cycle: SNR {o['steady']:.1f} dB typical, {hot.sum() * 64} samples 6 dB worse" + (f' (from {np.flatnonzero(hot)[0] * 64}) with {inhot * 100:.0f} % of the bit errors' if hot.any() else '')
          + '; error by frequency, low to high (dB): ' + ' '.join(f'{10 * np.log10(v / S.mean()):+.1f}' for v in S), flush=True)
    return o
def job(a):
    c, out = a; pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; fc = 5805e6 - m['centre_hz']
    ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); ix = ix[:nk]
    s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int32) - 4096, (x & 0xfff).astype(np.int32)); a0, a1 = np.searchsorted(ix['t'], [c['t1'] - c['us'] / 1e6 + 0.02, c['t1'] - 0.02])
    cut = np.r_[a0, 1 + a0 + np.flatnonzero((np.diff(ix['seq'][a0:a1].astype(np.int64)) != 1) | (ix['fl'][a0 + 1:a1] != 0)), a1]; F, slots, f = [], 0, None; step = int(fs * 0.05) // nb; ov = int(np.ceil(fs * 2.2 * N / c['rate'] / nb)) + 1
    for s, e in zip(cut[:-1], cut[1:]):
        for k in range(s, max(s + 1, e - ov), step):                       # 50 ms at a time, a frame of overlap
            j = min(e, k + step + ov)
            if (j - k) * nb / fs < 2.5 * 2 * N / c['rate']: continue
            x = np.asarray(w[k * nb:j * nb]); z = s12(x) + 1j * s12(x >> 12); r, _, g = rx(z - z.mean(), fs, fc, c['rate'], f); F += r; f = g if r else None
    return c['name'], F, int((c['us'] / 1e6 - 0.04) * c['rate'] / 2 / N), len(cut) - 2, (f or fc) - fc, c['rate']
def simz(x, rate, fs, snr, dip=False, seed=1):
    tr = true(rate) * (1 + 22e3 / 5805e6); n = int(len(x) / tr * fs); t = (np.arange(n * 8) + 0.5) / (8 * fs) * tr; i = np.minimum(t.astype(int), len(x) - 1); v = x[i]
    if dip: v = v * ((t - 30000) % NULL > 100)                              # 20 us of nothing
    z = v.reshape(-1, 8).mean(1) * np.exp(2j * np.pi * 5.022e6 * np.arange(n) / fs); g = np.random.default_rng(seed); p = np.sqrt(np.mean(np.abs(x) ** 2) / 10 ** (snr / 10) / (rate / 2) * fs / 2)
    return z + p * (g.normal(size=n) + 1j * g.normal(size=n))
def simjob(a):
    snr, dip, rate = a; z = simz(wave(150), rate, 20e6, snr, dip); F, slots, f = rx(z, 20e6, 5e6, rate); return snr, dip, rate, F, slots, f - 5e6
if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor
    if sys.argv[1] == 'gen':
        rate = float(sys.argv[4]) if len(sys.argv) > 4 else 5e6; x = wave(int(float(sys.argv[3]) * rate / 2 / N))
        if sys.argv[2].endswith('.cs16'): np.round(np.stack([x.real, x.imag], 1) * 63.99).astype('<i2').tofile(sys.argv[2]); sys.exit()
        i = np.round(-1024 + x.real).astype(int); q = np.round(-2 + 0.96 * x.imag + 0.01 * x.real).astype(int); np.save(sys.argv[2], ((i & 0xfff) | (q & 0xfff) << 16).astype('<u4'))
    if sys.argv[1] == 'eval':
        with ProcessPoolExecutor(4) as ex: R = [report(n + (f' ({g} gaps)' if g else ''), F, s, f, r) for n, F, s, g, f, r in ex.map(job, [(c, sys.argv[2]) for c in json.load(open(sys.argv[2] + '/bursts.json')) if 'bench' in c['name']])]
        if len(sys.argv) > 3: json.dump(R, open(sys.argv[3], 'w'), indent=1, default=float)
    if sys.argv[1] == 'sim':
        from math import erfc, sqrt
        with ProcessPoolExecutor(4) as ex:
            for snr, dip, rate, F, s, f in ex.map(simjob, [(10, 0, 5e6), (17, 0, 5e6), (25, 0, 5e6), (32, 0, 5e6), (60, 0, 5e6), (25, 1, 5e6), (25, 0, 4e6)]):
                o = report(f'sim {snr} dB' + (', dropouts' if dip else '') + ('' if rate == 5e6 else f', {rate / 1e6:g} MS/s'), F, s, f, rate); g = 10 ** (o.get('snr_med', 0) / 10)
                print('     theory at the measured SNR: ' + ', '.join(f'{M}: {4 / np.log2(M) * (1 - 1 / side(M)) * 0.5 * erfc(sqrt(3 * g / (M - 1) / 2)):.1e}' for M in MODS))
