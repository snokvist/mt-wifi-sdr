# wifi_np.frame() and the shaping filter in C (wifi_tx.c), for this PC and the Radxa.   Sender(up, down, taps, scale).packet(payload, seq, seed, mcs, khz, pre, post) -> int16 I, Q for the card
#   python3 -I wifi_c.py taps UP DOWN FILE.npy   makes the filter with sdr_tx.Shaper (needs scipy, so on this PC)
import ctypes as C, os, sys, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); L = C.CDLL(os.environ.get('WIFI_TX_SO', H + '/wifi_tx.so')); L.wtx_init(); MCS = dict(qpsk12=0, qpsk34=1, qam12=2, qam34=3); FS = 5e6; P = C.c_void_p
L.wtx_base.argtypes = [P, C.c_int, C.c_int, C.c_int, C.c_int, C.c_float, P]; L.wtx_frame.argtypes = [P, C.c_int, C.c_int, C.c_int, C.c_int, C.c_float, C.c_double, C.c_int, C.c_int, P, C.c_int, C.c_int, C.c_int, P, C.c_int, P, C.c_int]
def base(payload, seq, seed=93, rms=.19, mcs='qpsk12'):
    o = np.empty(L.wtx_samples(len(payload), MCS[mcs]), np.complex64); assert L.wtx_base(bytes(payload), len(payload), seq, seed, MCS[mcs], rms, o.ctypes.data) == len(o); return o
class Sender:
    """one per thread"""
    def __init__(s, up, down, h, scale=32767): s.up, s.down = up, down; s.h = np.ascontiguousarray(h, np.float32) * np.float32(scale); s.work = np.empty(400000, np.float32); s.out = np.empty((200000, 2), '<i2')
    def packet(s, payload, seq, seed=93, mcs='qpsk12', khz=0., pre=0, post=0, rms=.19):
        n = L.wtx_frame(bytes(payload), len(payload), seq, seed, MCS[mcs], rms, khz * 1e3 / FS, pre, post, s.h.ctypes.data, len(s.h), s.up, s.down, s.work.ctypes.data, len(s.work), s.out.ctypes.data, len(s.out))
        if n < 0: raise ValueError('wtx_frame')
        return s.out[:n].tobytes()
if __name__ == '__main__' and sys.argv[1:2] == ['taps']:
    sys.path.insert(0, os.path.expanduser('~/.cache/mt-tx/mt7921air/tools')); import sdr_tx; from fractions import Fraction; np.save(sys.argv[4], sdr_tx.Shaper(Fraction(int(sys.argv[2]), int(sys.argv[3]))).h.astype(np.float32))
