# Each modulation of wifi_np.py through gr-ieee802-11's receiver, with noise; and QPSK 1/2 the same as before.  . env.sh; python3 link/mcs_check.py
import os, random, sys; H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, H + '/..']
import numpy as np, pmt, wifi_np as W; from gnuradio import blocks, gr; from loop import phy, Got
def dec(z):
    tb = gr.top_block(); p = phy('LMS'); tb.connect(blocks.vector_source_c(z.astype(np.complex64).tolist()), p, blocks.null_sink(8)); g = Got(); tb.msg_connect((p, 'mac_out'), (g, 'in')); tb.start(); p.ieee802_11_mapper_0.to_basic_block()._post(pmt.intern('system'), pmt.cons(pmt.intern('done'), pmt.from_long(1))); tb.wait(); return [m[24:] for m in g.m]
rng = np.random.default_rng(1)
for m in W.MCS:
    for n in (100, 1500):
        P = [random.Random(k).randbytes(n) for k in range(20)]; X = [W.frame(p, k, 1 + k, mcs=m) for k, p in enumerate(P)]; z = np.concatenate([np.zeros(3000)] + [np.r_[x, np.zeros(2000)] for x in X] + [np.zeros(100000)]); o = []
        for snr in (30, 20, 14, 10): y = z + .19 * 10 ** (-snr / 20) / np.sqrt(2) * (rng.normal(size=len(z)) + 1j * rng.normal(size=len(z))); o.append(f'{snr} dB: {len(set(dec(y)) & set(P))}')
        print(f'RESULT {m} {n} bytes, {len(X[0]) / 5e6 * 1e3:.2f} ms on air, right of 20 at', ', '.join(o), flush=True)
