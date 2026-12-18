# mt-wifi-sdr evidence (FINDINGS "TX"): where does the QPSK error (EVM) come from? Same pattern as qpsk.py, but the phase
# is tracked while the equaliser is trained, and the error is split into parts.
#   evm.py sim                 old and new demodulator on simulated captures with known noise, drift and late samples
#   evm.py eval OUTDIR         an air_sweep.py recording (bursts.json), per stretch and in total
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qpsk
NS, L, W = qpsk.NS, 24, 64
box = lambda x, n: np.convolve(x, np.ones(n), 'same') / np.convolve(np.ones(len(x)), np.ones(n), 'same')
def prep(z, fs, f, true4):
    """band-limit around f and resample to true4 (4 samples per true symbol)"""
    n = len(z); Z = np.fft.fft(z * np.exp(-2j * np.pi * f * np.arange(n) / fs)); k = np.fft.fftfreq(n, 1 / fs)
    Z[np.abs(k) > 0.76 * true4 / 4] = 0; h = n // 2
    up = np.fft.ifft(np.concatenate([Z[:h], np.zeros(7 * n, complex), Z[h:]])) * 8
    t = np.arange(int((n - 2) / fs * true4)) / true4 * fs * 8; i = t.astype(int); return up[i] + (up[i + 1] - up[i]) * (t - i)
def analyse(z, fs, f0, rxoff, rate, off=None):
    nom = 128e6 * 256 / round(128e6 * 256 / rate) * 2                       # true samples/s x 2 = 4 per symbol
    y = prep(z, fs, f0, nom); P = np.abs(np.fft.fft(y ** 4 * np.hanning(len(y)), 4 * len(y))); fr = np.fft.fftfreq(4 * len(y), 1 / nom)
    ok = np.abs(fr) < 60e3; f = f0 + fr[ok][np.argmax(P[ok])] / 4
    true4 = nom * (1 + (f - rxoff) / 5805e6); y = prep(z, fs, f, true4)
    ref = np.zeros(4 * NS, complex); ref[::4] = qpsk.syms
    lag = int(np.argmax(np.abs(np.fft.ifft(np.fft.fft(y[:8192], 4 * NS) * np.conj(np.fft.fft(ref))))))
    idx = np.arange(lag % 4 + 32, len(y) - 32, 4); pos = ((idx - lag) // 4) % NS; s = qpsk.syms[pos]
    mat = lambda v, o=0: np.stack([v[idx + d + o] for d in range(-L // 2, L // 2 + 1)], 1)
    A = mat(y); half = len(idx) // 2; tr = slice(0, half); te = slice(half, len(idx)); ph = np.zeros(len(idx))
    # start the phase from short blocks, then alternate equaliser and phase
    g = np.linalg.lstsq(A[:512], s[:512], rcond=None)[0]
    for it in range(8):
        e = A @ g
        ph = np.angle(box(e * np.conj(s), W)) if it > 1 else ph
        if it <= 1:                                                           # grow outwards from the trained block
            m = min(len(idx), 512 * 4 ** (it + 1)); p = np.angle(box(e * np.conj(s), W)); ph = p
        g = np.linalg.lstsq(A[tr] * np.exp(-1j * ph[tr])[:, None], s[tr], rcond=None)[0]
        ph = np.angle(box((A @ g) * np.conj(s), W))
    r = np.exp(-1j * ph); e = (A @ g) * r; plain = (e - s)[te]
    # then follow the slow level too (64 symbols, 26 us at 5 MS/s), as receivers do: what is left is the signal's own error
    for it in range(4):
        u = A @ g; k = box(np.real(u * r * np.conj(s)), W); g = np.linalg.lstsq(A[tr] * (r / k)[tr][:, None], s[tr], rcond=None)[0]; r = np.exp(-1j * np.angle(box((A @ g) * np.conj(s), W)))
    r = r / box(np.real((A @ g) * r * np.conj(s)), W); e = (A @ g) * r; err = (e - s)[te]
    evm = lambda x: np.sqrt(np.mean(np.abs(x) ** 2)) * 100
    d = (((mat(y, 1) - mat(y, -1)) @ g) * r / 2)[te]                          # change per quarter symbol: the shape of a timing error
    n = 8; tau = box(np.real(err * np.conj(d)), n) / box(np.abs(d) ** 2, n)
    left = err - tau * d
    out = dict(plain=evm(plain), level=float(np.ptp(np.abs(1 / r)) * 100), evm=evm(err), timing=np.sqrt(max(0, evm(err) ** 2 - evm(left) ** 2 * (2 * n) / (2 * n - 1))), tau_ns=float(tau.std() * 1e9 / true4),
               wrong=int(np.sum((e.real * s.real < 0)[te] | (e.imag * s.imag < 0)[te])), n=len(idx) - half, f=f,
               drift=float(np.ptp(np.unwrap(ph)) / 2 / np.pi), pos=pos[te], err=err, tau=tau * 1e9 / true4, s=s[te], e=e[te])
    if off is not None: yo = prep(off, fs, f, true4); m = np.lib.stride_tricks.sliding_window_view(yo, L + 1)[::4]; out['noise'] = evm(m @ g)
    return out
if __name__ == '__main__' and sys.argv[1] == 'sim':
    tr = 5e6 * (6553.6 / 6554) * (1 + 22e3 / 5805e6); n = 81920; rng = np.random.default_rng(3); w = qpsk.wave()
    print('noise only EVM / extra          old demod   new demod: EVM, timing part (tau rms), noise from tone-off')
    for name, snr, wander, late in (('25 dB', 25, 0, 0), ('25 dB, phase wander 20 deg/ms', 25, 20, 0), ('25 dB, phase wander 60 deg/ms', 25, 60, 0), ('25 dB, 5 kHz/s.. 100 Hz off', 25, -1, 0), ('25 dB, 8 in 50 samples 60 ns late', 25, 0, 60e-9)):
        t = np.arange(n * 8) / 160e6; u = t - late * (((t * tr) % 50) < 8); hi = w[(u * tr).astype(int) % (2 * qpsk.NS)].reshape(-1, 8).mean(1)
        p = np.sqrt(np.mean(np.abs(hi) ** 2) / 10 ** (snr / 10) * 4); nz = lambda: p * (rng.normal(size=n) + 1j * rng.normal(size=n))
        step = np.deg2rad(abs(wander)) / np.sqrt(20000); walk = np.cumsum(rng.normal(size=n)) * step if wander > 0 else (2 * np.pi * 1e5 / 2 * (np.arange(n) / 20e6) ** 2 if wander < 0 else 0)
        z = hi * np.exp(2j * np.pi * 5.022e6 * np.arange(n) / 20e6 + 1j * walk) + nz()
        old = qpsk.demod(z, 20e6, 5.02e6, 5e6)[0]; o = analyse(z, 20e6, 5.02e6, 5e6, 5e6, nz())
        print(f'{name:36s} {old:5.1f} %     {o["evm"]:5.1f} %, {o["timing"]:4.1f} % ({o["tau_ns"]:.0f} ns), {o["noise"]:4.1f} %')
def job(a):
    c, bus, out = a; pre = f'{out}/{bus}'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
    ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); N = 10 if bus == 'bus8' else 1      # bus 1 is gapped: single banks
    s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
    def get(st):
        k = int(np.searchsorted(ix['t'][:nk], st)); b = ix[k:k + N]
        if len(b) < N or np.any(np.diff(b['seq'].astype(np.int64)) != 1) or np.any(b['fl']) or (N > 1 and abs((b['t'][-1] - b['t'][0]) * fs / nb / (N - 1) - 1) > 0.2): return None
        x = np.asarray(w[k * nb:(k + N) * nb]); z = s12(x) + 1j * s12(x >> 12); return z - z.mean()
    t0 = c['t1'] - c['us'] / 1e6; off = [x for x in (get(c['quiet'] + 0.02 * i) for i in range(8)) if x is not None]
    rx = 5805e6 - m['centre_hz']; R = []; o8 = []
    for i, st in enumerate(np.linspace(t0 + 0.1, c['t1'] - 0.1, 40 if N > 1 else 400)):
        z = get(st)
        if z is None: continue
        o = analyse(z, fs, rx + (22e3 if bus == 'bus8' else -41e3), rx, c['rate'], off[i % len(off)] if off else None)
        o8.append(qpsk.demod(z, fs, rx + (22e3 if bus == 'bus8' else -41e3), rx)[0]); R.append(o)
    if not R: return f"{c['name']:18s} {bus}: no contiguous stretch"
    q = lambda k: np.array([o.get(k, np.nan) for o in R]); err = np.concatenate([o['err'] for o in R]); pos = np.concatenate([o['pos'] for o in R]); s = np.concatenate([o['s'] for o in R])
    n = np.bincount(pos, minlength=NS); mu = (np.bincount(pos, err.real, NS) + 1j * np.bincount(pos, err.imag, NS)) / np.maximum(n, 1); u = n > 3
    tot = np.mean([np.mean(np.abs(err[pos == p] - mu[p]) ** 2) * n[p] / (n[p] - 1) for p in np.flatnonzero(u)[::7]]); allp = np.mean(np.abs(err) ** 2)
    e2 = np.sort(np.abs(err) ** 2)[::-1]; bp = pos % 2048; prof = np.array([np.sqrt(np.mean(np.abs(err[(bp >= a) & (bp < a + 64)]) ** 2)) * 100 for a in range(0, 2048, 64)])
    inst = np.sqrt(np.convolve(np.abs(R[0]['err']) ** 2, np.ones(64) / 64, 'valid')) * 100
    return (f"{c['name']:18s} {bus}: EVM old {np.median(o8):5.1f} % ({min(o8):.1f}-{max(o8):.1f}), phase tracked {np.median(q('plain')):.1f} %, level tracked too {np.median(q('evm')):.1f} % ({q('evm').min():.1f}-{q('evm').max():.1f}), wrong {int(q('wrong').sum())} of {int(q('n').sum())}\n"
            f"     parts: tone-off noise {np.nanmedian(q('noise')):.1f} %, timing {np.median(q('timing')):.1f} % ({np.median(q('tau_ns')):.0f} ns), level swing per stretch {np.median(q('level')):.0f} %, same at each pattern place {np.sqrt(max(0, allp - tot)) * 100:.1f} %; "
            f"worst 5 % of symbols hold {e2[:len(e2) // 20].sum() / e2.sum() * 100:.0f} % (noise alone: 20)\n"
            f"     phase drift per stretch {np.median(q('drift')) * 360:.0f} deg (max {q('drift').max() * 360:.0f}); EVM over the 2048-symbol block: first 64 {prof[0]:.1f} %, rest {prof[1:].min():.1f}-{prof[1:].max():.1f} %; over time in one stretch (64 symbols) {np.percentile(inst, 5):.1f}-{np.percentile(inst, 95):.1f} %")
if __name__ == '__main__' and sys.argv[1] == 'eval':
    # QFS sets qpsk.py's nominal rate, so one process per rate: evaluate the bursts of QFS only
    from concurrent.futures import ProcessPoolExecutor
    out = sys.argv[2]; B = json.load(open(out + '/bursts.json')); qt = B[0]['t1'] - B[0]['us'] / 1e6 - 0.6     # quiet: before the first burst
    jobs = [(dict(c, quiet=qt), b, out) for c in B for b in ('bus8', 'bus1') if c['kind'] == 'qpsk' and c['rate'] == qpsk.FS]
    with ProcessPoolExecutor(4) as ex:
        for t in ex.map(job, jobs): print(t, flush=True)
