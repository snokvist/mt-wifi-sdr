# What is the error of a recorded burst made of? Least squares of the symbol errors against: a constant (carrier), conj(x) (image), x|x|^2, and a sample
# issued late, by its place in the card's block of 4096 (64 bins; a sample d late leaves the old value there: error d/T (x[n-1] - x[n])). Then, from what is
# left, the size of the timing jitter that changes from sample to sample: error power against |x[n] - x[n-1]|^2.
#   python3 -I budget.py REPO OUTDIR BUS RUN [NPZ]
import importlib.util, json, sys
import numpy as np
sys.argv, A = ['air.py', 'none', sys.argv[1]], sys.argv; HERE = A[0].rsplit('/', 1)[0]
src = open(HERE + '/air.py').read().rsplit('\ndict(send=', 1)[0]; exec(src); B_ = B
def frames(r, i, j, rate, piece=.2):
    F = []; f = 5e6; st = int(piece * FS / NB); ov = 2.3 * 2 * B.N / rate
    for k in range(i, j - int(ov * FS / NB), st): y = r.z(k, min(j, k + st + int(np.ceil(ov * FS / NB)))); G, _, f = B.rx(y - y.mean(), FS, 5e6, rate); F += G
    return {x['n']: x for x in F}
def budget(F, rate, tone, npz=None, BINS=64, most=int(__import__("os").environ.get("MOST", 450))):
    T = 128e6 / rate; N = B.N; h = B.rrc(2); D = B.DATA; g = 512 / 10 ** (8.5 / 20) / np.sqrt(.5); ns = sorted(F); K = 6 + BINS
    H = np.fft.fft(np.r_[h[len(h) // 2:], np.zeros(2 * N - len(h)), h[:len(h) // 2]]); M = np.zeros((K, K)); V = np.zeros(K); P = 0; cnt = 0; keep = []
    for n in ns[::max(1, len(ns) // most)]:
        s = np.concatenate([B.frame(m)[0] if m >= 0 else np.zeros(N) for m in (n - 1, n, n + 1)]); up = np.zeros(6 * N, complex); up[::2] = s
        x = np.convolve(up, h, 'same')[2 * N - 1:4 * N]; d = x[:-1] - x[1:]; x = x[1:]; pos = (tone + n * 2 * N + np.arange(2 * N)) % 4096
        flt = lambda c: np.fft.ifft(np.fft.fft(c) * H)[::2][D]; b = pos * BINS // 4096
        C = [flt(np.ones(2 * N)), flt(np.conj(x)), flt(x * np.abs(x) ** 2 / np.mean(np.abs(x) ** 2))]; Z = np.zeros((BINS, 2 * N), complex); Z[b, np.arange(2 * N)] = d; Z = np.fft.ifft(np.fft.fft(Z, axis=1) * H, axis=1)[:, ::2][:, D] / T
        X = np.stack([c * u for c in C for u in (1, 1j)] + list(Z)); X = np.concatenate([X.real, X.imag], 1); e = F[n]['err'][D]; y = np.r_[e.real, e.imag]
        M += X @ X.T; V += X @ y; P += y @ y; cnt += len(D)
        keep.append((e, X.astype(np.float32), np.abs(np.fft.ifft(np.fft.fft(np.abs(d) ** 2) * np.fft.fft(np.r_[np.abs(h[len(h) // 2:]) ** 2, np.zeros(2 * N - len(h)), np.abs(h[:len(h) // 2]) ** 2])))[::2][D], b[::2][D]))
    c = np.linalg.solve(M + np.eye(K) * 1e-6 * np.trace(M) / K, V); P /= cnt
    def part(ix): m = np.zeros(K); m[ix] = c[ix]; return 2 * m @ V / cnt - m @ M @ m / cnt * 1.0
    dc = c[0] + 1j * c[1]; late = c[6:]
    R = []; Q = []; BB = []
    for e, X, q, b in keep: v = c @ X; k = len(D); R.append(np.abs(e - v[:k] - 1j * v[k:]) ** 2); Q.append(q); BB.append(b)
    R = np.concatenate(R); Q = np.concatenate(Q); BB = np.concatenate(BB); a = np.polyfit(Q, R, 1); bin_r = np.bincount(BB, R, BINS) / np.maximum(1, np.bincount(BB, minlength=BINS))
    jb = [np.sqrt(max(0, np.polyfit(Q[BB == k], R[BB == k], 1)[0])) * T for k in range(BINS)]
    say = lambda k, p: print(f'     {k:44s}{100 * p / P:6.1f} %   {db(p):6.1f} dB')
    print(f'  {len(keep)} frames, error {db(P):.1f} dB to the signal, one sample = {T:.2f} cycles'); say('carrier', part([0, 1])); say('image', part([2, 3])); say('x|x|^2', part([4, 5])); say('mean lateness by place in the block', part(range(6, K)))
    say('jitter from sample to sample', a[0] * Q.mean()); say('rest', a[1])
    print(f'     carrier in DAC steps (I, Q): {dc.real * g:+.1f} {dc.imag * g:+.1f}; jitter {np.sqrt(max(a[0], 0)) * T:.2f} cycles rms')
    l = late - np.median(late); print('     mean lateness, cycles, by 64 samples from the block start:\n       ' + '\n       '.join(' '.join(f'{v:6.1f}' for v in l[k:k + 16]) for k in range(0, BINS, 16)))
    print('     jitter, cycles rms, same places:\n       ' + '\n       '.join(' '.join(f'{v:6.1f}' for v in jb[k:k + 16]) for k in range(0, BINS, 16)))
    if npz: np.savez(npz, late=l, jit=jb, bin_r=bin_r)
if __name__ == '__main__':
    if A[2] == 'sim':                                               # known: 2 cycles late in samples 0..255, jitter of 1.5 cycles rms, carrier 8 steps in I
        for rate in (5e6, 7.5e6):
            T = 128e6 / rate; o = 16; x = B.wave(60); rg = np.random.default_rng(1); tone = int(.5 * rate); p = (tone + np.arange(len(x))) % 4096; d = 4 + 4 * (p < 256) + rg.uniform(-1, 1, len(x)) * 1.5 * np.sqrt(3); d = np.clip(d, 0, None)
            U = 64; n = int(len(x) / B.true(rate) * FS / (1 + 22e3 / 5805e6)); e = np.zeros(n, complex); xx = np.r_[0, x + 8]; t0 = (np.arange(len(x)) + d / T) / (B.true(rate) * (1 + 22e3 / 5805e6)) * FS
            cum = np.zeros(n + 2, complex); k = t0.astype(int); fr = t0 - k; dx = np.diff(xx); ok = k < n; np.add.at(cum, k[ok], dx[ok] * (1 - fr[ok])); np.add.at(cum, k[ok] + 1, dx[ok] * fr[ok]); z = np.cumsum(cum)[:n] * np.exp(2j * np.pi * 5.022e6 * np.arange(n) / FS)
            G, _, _ = B.rx(z, FS, 5e6, rate); print(f'sim {rate / 1e6} MS/s'); budget({v["n"]: v for v in G}, rate, tone)
    else:
        LONG and None; r = Rec(A[2], A[3]); x = json.load(open(A[2] + '/runs.json'))[int(A[4])]; i, j = r.span(x['t0'], min(x['t1'], x['t0'] + 3)); a, _ = r.power(i, j, 2); fl = np.median(r.power(*r.span(x['t0'] - .5, x['t0'] - .1))[0]); on = np.flatnonzero(a > fl + 10) * 2
        i0, i1 = i + on[0], i + on[0] + int(1.75 * FS / NB) if LONG else i + on[-1]; print(f"=== receiver on bus {A[3]}: {x['name']}"); budget(frames(r, i0 + int(.56 * FS / NB), i1 - int(.03 * FS / NB), x['rate']), x['rate'], int(.5 * x['rate']), A[5] if len(A) > 5 else None)
