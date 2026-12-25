# SNR of the strength steps, by receiver.   python3 -I snr.py ../2026-12-25-bus-clock REPO OUTDIR BUS
import json, os, sys; import numpy as np
A = sys.argv; sys.argv = ['air.py', 'none', A[2]]; exec(open(A[1] + '/air.py').read().rsplit('\ndict(send=', 1)[0])
os.makedirs(A[3] + f'/l{A[4]}', exist_ok=True)
for e in ('banks', 'u64'):
    p = A[3] + f'/l{A[4]}/rx{A[4]}.{e}'; os.path.exists(p) or os.symlink(A[3] + f'/s-{A[4]}.{e}', p)
r = Rec(A[3] + f'/l{A[4]}', A[4])
for x in json.load(open(A[3] + '/runs.json')):
    i, j = r.span(x['t0'] - .1, x['t1'] + .1); a, _ = r.power(i, j, 2); on = i + 2 * np.flatnonzero(a > np.median(a[:4]) + 15); print('receiver', A[4], end='', flush=True); quality((r, on[0] + 100, on[-1] - 60), 7.5e6 + 2, x['name'])
