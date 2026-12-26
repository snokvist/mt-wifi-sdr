# frames of GNU Radio (live3.py file ...) against wifi_np.py, with every scrambler seed: the same samples?   python3 -I wifi_np_check.py FILE.c64 COUNT
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import numpy as np, random, wifi_np as W
x = np.fromfile(sys.argv[1], np.complex64); on = np.flatnonzero(abs(x) > 1e-4); st = on[np.r_[True, np.diff(on) > 400]]; print(len(st), 'frames'); worst = -999
for k, a in enumerate(st[:int(sys.argv[2])]):
    best = None
    for seed in range(1, 128):
        for n in ((100,) if (len(st) > k + 1 and abs(x[a + 2300:a + 2400]).max() < 1e-4) else (1500,)):
            pl = k.to_bytes(4, 'little') + random.Random(k).randbytes(n - 4); y = W.frame(pl, k, seed)
            for o in range(-2, 3):
                z = x[a + o:a + o + 1100] if a + o >= 0 else x[:0]
                if len(z) < 1100: continue
                m = 420; g = np.vdot(y[400:1100], z[400:1100]) / np.vdot(y[400:1100], y[400:1100]); e = 10 * np.log10(np.mean(abs(z[400:1100] - g * y[400:1100]) ** 2) / np.mean(abs(z[400:1100]) ** 2) + 1e-20)
                if best is None or e < best[0]: best = (e, seed, n, o, abs(g))
    e, seed, n, o, g = best; pl = k.to_bytes(4, 'little') + random.Random(k).randbytes(n - 4); y = W.frame(pl, k, seed); z = x[a + o:a + o + len(y)]; d = abs(z - y * np.vdot(y, z) / np.vdot(y, y)) ** 2; e = 10 * np.log10(d.mean() / np.mean(abs(z) ** 2)); j = [round(float(10 * np.log10(d[u:v].mean() / np.mean(abs(z) ** 2) + 1e-20))) for u, v in ((0, 160), (160, 320), (320, 400), (400, len(y)))]; worst = max(worst, e)
    print(f'frame {k}: {n} bytes, seed {seed}, scale {g:.3f}, difference {e:.0f} dB; short, long training, SIGNAL, data: {j}')
print('worst', round(worst), 'dB')
