# tx_null.busy() on recordings (local) and simulated channels.   python3 -I busy.py TOOLS_DIR
import os, sys, json; sys.path.insert(0, sys.argv[1]); import tx_null as N, numpy as np
C = os.path.expanduser('~/.cache/mt-tx/')
for d in ('busair-2', 'busair-3', 'busair-5'):
    x = json.load(open(C + d + '/runs.json')); r = N.Recording(f'{C}{d}/rx2'); i, j = np.searchsorted(r.t, [x[0]['t0'] - .8, x[0]['t0'] - .05]); print(d, 'before the first burst:', N.busy(r, max(i, 1), j) or 'quiet', '; during it:', N.busy(r, *np.searchsorted(r.t, [x[0]['t0'] + .3, x[0]['t0'] + .9])))
class Fake:
    def __init__(s, z): s.x = z; n = len(z) // N.NB; s.ix = dict(seq=np.arange(n, dtype='<u8'), fl=np.zeros(n, '<u4')); s.n = n
    def z(s, i, j): return s.x[i * N.NB:j * N.NB]
g = np.random.default_rng(1); n = 1200 * N.NB; noise = 10 ** (-60 / 20) * (g.normal(size=n) + 1j * g.normal(size=n)) / 2 ** .5; t = np.arange(n) / N.FS
on = np.repeat(np.arange(1200) % 10 < 2, N.NB)
for name, z in dict(zeros=0 * noise, constant=0 * noise + .2, noise=noise, wifi_20_percent=noise + on * noise * 100, wifi_3_percent=noise + np.repeat(np.arange(1200) % 33 < 1, N.NB) * noise * 100, carrier_2_5_up=noise + .1 * np.exp(2j * np.pi * 7.5e6 * t), carrier_3_down=noise + .1 * np.exp(2j * np.pi * 2e6 * t)).items(): print(name, '->', N.busy(Fake(z.astype(np.complex64)), 0, 1200) or 'quiet')
# a weak carrier left on, added to the quiet part of a recording: does line() tell?
x = json.load(open(C + 'busair-5/runs.json')); r = N.Recording(C + 'busair-5/rx2'); i, j = np.searchsorted(r.t, [x[0]['t0'] - .8, x[0]['t0'] - .05]); i = max(i, 1); z = r.z(i, j); l0 = N.line(r, i, j); t = np.arange(len(z)) / N.FS
for d in (-95, -90, -85, -80, -62): f = Fake((z + 10 ** (d / 20) * np.exp(2j * np.pi * (N.OFF + 300) * t)).astype(np.complex64)); l = N.line(f, 0, f.n); print(f'carrier of {d} dBFS left on: busy() {N.busy(f, 0, f.n) or "quiet"}, line {l - l0:+.0f} dB over before ({l0:.0f}) ->', 'noticed' if l > l0 + 6 else 'missed')
