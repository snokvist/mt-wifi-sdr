# Packets of several modulations taking turns, for strength.py / far7.py: number = step * 100000 + k; the modulation is KIND[k % len]
import random, struct, numpy as np, wifi_np as W
KIND = [(m, n) for n in (100, 100, 1500) for m in ('qpsk12', 'qam34', 'qam12')]
def body(step, k): n = KIND[k % len(KIND)][1]; return struct.pack('<I', step * 100000 + k) + random.Random(step * 100000 + k).randbytes(n - 4)
def make(step, k, khz, fs=5e6): m, n = KIND[k % len(KIND)]; x = np.r_[np.zeros(250), W.frame(body(step, k), k, 1 + k % 127, mcs=m), np.zeros(250)]; return x * np.exp(2j * np.pi * khz * 1e3 / fs * np.arange(len(x)))
def paced(shape, step, khz, secs, per=100):
    import time; X = [shape(make(step, k, khz)) for k in range(int(secs * per))]; t = time.monotonic()          # all made before the first goes out
    for k, x in enumerate(X):
        if (w := t + k / per - time.monotonic()) > 0: time.sleep(w)
        yield x
