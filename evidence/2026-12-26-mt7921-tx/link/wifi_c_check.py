# wifi_tx.c against wifi_np.py + scipy: python3 -I wifi_c_check.py
import os, sys, time; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, wifi_np as W, wifi_c as X; from scipy.signal import upfirdn
r = np.random.default_rng(1); worst = 0; H = X.H; wo = wd = 0; n = 0
for mcs in W.MCS:
    for l in (0, 1, 2, 3, 50, 96, 100, 101, 737, 1499, 1500, 2372, *map(int, r.integers(0, 2000, 12))):
        p = r.bytes(l); q, s = int(r.integers(0, 9000)), int(r.integers(1, 128)); a = W.frame(p, q, s, mcs=mcs); b = X.base(p, q, s, mcs=mcs); assert len(a) == len(b), (mcs, l, len(a), len(b)); worst = max(worst, abs(a - b).max()); n += 1
        for up, down in ((16, 15), (3, 2)):
            h = np.load(f'{H}/taps-{up}-{down}.npy'); S = X.Sender(up, down, h); f = float(r.uniform(-90, 90)); y = np.frombuffer(S.packet(p, q, s, mcs, f, 250, 500), '<i2').reshape(-1, 2).astype(int)
            x = np.r_[np.zeros(250), a, np.zeros(500)]; x = x * np.exp(2j * np.pi * f * 1e3 / 5e6 * np.arange(len(x))); z = upfirdn(h.astype(float) * 32767, x, up, down); z = np.rint(np.clip(np.stack([z.real, z.imag], 1), -32767, 32767)).astype(int)
            assert y.shape == z.shape, (y.shape, z.shape); wd = max(wd, abs(y - z).max())
print(f'{n} frames, 4 modulations: largest difference to numpy {worst:.1e} (rms of the signal .19); after shaping and turning, two rates: {wd} of 32767'); assert worst < 2e-6 and wd <= 2
for bad in ((bytes(2373), 'qpsk12'), ): 
    try: X.Sender(16, 15, h).packet(bad[0], 0, 93, bad[1]); print('NOT REFUSED')
    except ValueError: print('too long a packet: refused')
S = X.Sender(16, 15, np.load(H + '/taps-16-15.npy'))
for l, m in ((100, 'qpsk12'), (100, 'qam12'), (1500, 'qam12'), (1500, 'qam34')):
    t = []
    for k in range(300): a = time.perf_counter(); S.packet(bytes(l), k, 93, m, 55., 250, 250); t.append(time.perf_counter() - a)
    print(f'{l} bytes {m}: {1e3 * np.median(t):.3f} ms, 99 % {1e3 * np.percentile(t, 99):.3f}')
