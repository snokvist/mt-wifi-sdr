# mt-wifi-sdr evidence: a wsdr_rxtest recording (u64 banks) while it is still being written: 40 MS/s around 5795 MHz
import numpy as np
DT = [('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]; NB, FS = 8192, 40e6
s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
class Rec:
    def __init__(s, out): s.ix = np.fromfile(out + '/bus8.banks', DT); s.w = np.memmap(out + '/bus8.u64', '<u8', mode='r'); s.n = min(len(s.ix), len(s.w) // NB); s.t = s.ix['t'][:s.n]
    def z(s, k): x = np.asarray(s.w[k * NB:(k + 1) * NB]); return (s12(x) + 1j * s12(x >> 12)).astype(np.complex64) / 2048
WIN = np.hanning(NB).astype(np.float32)
def spec(z): return np.fft.fftshift(np.abs(np.fft.fft((z - z.mean()) * WIN)) ** 2) / NB / (WIN ** 2).sum()      # sums to the mean power
def psd(r, a, b, most=400):
    i, j = np.searchsorted(r.t, [a, b]); ks = range(i, j, max(1, (j - i) // most)); P = 0
    for k in ks: P = P + spec(r.z(k))
    if not len(ks): raise RuntimeError('no samples there')
    return P / len(ks), len(ks)
F = np.fft.fftshift(np.fft.fftfreq(NB, 1 / FS))
def band(q, f, h): return float(10 * np.log10(q[np.abs(F - f) < h].sum() + 1e-15))                          # dBFS in f +- h, Hz from the centre
