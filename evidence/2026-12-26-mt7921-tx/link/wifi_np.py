# One 802.11a frame at 5 MS/s with numpy only, QPSK 1/2 (3 Mbit/s here) or up to 16-QAM 3/4 (9): for the few short packets of the way back.   python3 -I wifi_np.py: speed; check against GNU Radio: wifi_np_check.py
import zlib, numpy as np
SA = bytes([0x57, 0x42, 0x75, 0x05, 0xd6, 0x00]); DA = b'\x42' * 6
_S = np.zeros(53, complex); _S[[2, 10, 22, 34, 38, 42, 50]] = 0
for k, s in zip((-24, -20, -16, -12, -8, -4, 4, 8, 12, 16, 20, 24), (1, -1, 1, -1, -1, 1, -1, -1, 1, 1, 1, 1)): _S[k + 26] = s * (1 + 1j) * np.sqrt(13 / 6)
_L = np.array([1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1, 1, 1, 1, 0, 1, -1, -1, 1, 1, -1, 1, -1, 1, -1, -1, -1, -1, -1, 1, 1, -1, -1, 1, -1, 1, -1, 1, 1, 1, 1], complex)
def ofdm(X):
    """rows of subcarriers -26..26 -> time, 64 samples each, rms 1 with 52 carriers of power 1"""
    F = np.zeros((len(X), 64), complex); F[:, np.arange(-26, 27) % 64] = X; return np.fft.ifft(F, axis=1) * 64 / np.sqrt(52)
def lfsr(seed, n):
    s = [seed >> i & 1 for i in range(7)]; o = np.zeros(n, np.uint8)          # s[0] = x1 .. s[6] = x7
    for i in range(n): b = s[6] ^ s[3]; o[i] = b; s = [b] + s[:6]
    return o
POL = 1 - 2. * lfsr(127, 127); SEQ = {}
G = [np.array([int(c) for c in g]) for g in ('1011011', '1111001')]
TAP = [np.flatnonzero(g) for g in G]
def conv(b):
    p = np.r_[np.zeros(6, np.uint8), b.astype(np.uint8)]; n = len(b); o = np.empty((n, 2), np.uint8)
    for j, tap in enumerate(TAP):
        a = p[6 - tap[0]:6 - tap[0] + n].copy()
        for k in tap[1:]: a ^= p[6 - k:6 - k + n]
        o[:, j] = a
    return o.ravel()
def inter(c, n, bpsc): k = np.arange(n); s = max(bpsc // 2, 1); i = n // 16 * (k % 16) + k // 16; j = s * (i // s) + (i + n - 16 * i // n) % s; o = np.empty_like(c.reshape(-1, n)); o[:, j] = c.reshape(-1, n); return o
DATA = np.array([k for k in range(-26, 27) if k not in (-21, -7, 0, 7, 21)]) + 26
def symbols(points, first):
    X = np.zeros((len(points), 53), complex); X[:, DATA] = points; X[:, [5, 19, 33, 47]] = np.array([1, 1, 1, -1]) * POL[(first + np.arange(len(points))) % 127][:, None]; t = ofdm(X); return np.concatenate([t[:, 48:], t], 1)
def psdu(payload, seq): m = b'\x08\x00\x00\x00' + DA + SA + SA + (seq % 4096 << 4).to_bytes(2, 'little') + payload; return m + zlib.crc32(m).to_bytes(4, 'little')
# name: RATE bits, bits a carrier, data bits a symbol, which of 6 coded bits go out
MCS = dict(qpsk12=((0, 1, 0, 1), 2, 48, None), qpsk34=((0, 1, 1, 1), 2, 72, (0, 1, 2, 5)), qam12=((1, 0, 0, 1), 4, 96, None), qam34=((1, 0, 1, 1), 4, 144, (0, 1, 2, 5)))
def frame(payload, seq, seed=93, rms=.19, mcs='qpsk12'):
    R, bpsc, nd, keep = MCS[mcs]; d = psdu(payload, seq); n = len(d); sig = np.array([*R, 0] + [n >> i & 1 for i in range(12)]); sig = np.r_[sig, sig.sum() % 2, np.zeros(6, int)]
    nb = -(-(16 + 8 * n + 6) // nd) * nd; b = np.zeros(nb, int); b[16:16 + 8 * n] = np.unpackbits(np.frombuffer(d, np.uint8), bitorder='little')
    if seed not in SEQ: SEQ[seed] = lfsr(seed, 127)
    b ^= np.resize(SEQ[seed], nb); b[16 + 8 * n:22 + 8 * n] = 0; c = conv(b)
    if keep: c = c.reshape(-1, 6)[:, keep].ravel()
    q = inter(c, 48 * bpsc, bpsc)
    if bpsc == 2: q = 2. * q - 1; q = (q[:, ::2] + 1j * q[:, 1::2]) / np.sqrt(2)
    else: q = q.reshape(len(q), -1, 4).astype(float); v = lambda a, b: (2 * a - 1) * (3 - 2 * b); q = (v(q[..., 0], q[..., 1]) + 1j * v(q[..., 2], q[..., 3])) / np.sqrt(10)          # 00 -3, 01 -1, 11 1, 10 3
    s = ofdm(_S[None])[0]; l = ofdm(_L[None])[0]
    return (np.concatenate([np.tile(s[:16], 10), l[32:], l, l, symbols(2. * inter(conv(sig), 48, 1) - 1, 0).ravel(), symbols(q, 1).ravel()]) * rms).astype(np.complex64)
if __name__ == '__main__':
    import time; t = time.perf_counter(); [frame(bytes(100), k) for k in range(200)]; print(f'{(time.perf_counter() - t) * 5:.2f} ms for a frame of 100 bytes, {len(frame(bytes(100), 0)) / 5e6 * 1e3:.2f} ms on air')
