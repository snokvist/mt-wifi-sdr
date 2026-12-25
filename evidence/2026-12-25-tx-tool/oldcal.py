# tools/tx_null.py on the recording of the calibration of 2026-12-25 17:53 (air5; the recording stays local): it found I -0.6, Q +8.0 then.   python3 -I oldcal.py TOOLS_DIR
import json, os, sys; sys.path.insert(0, sys.argv[1]); import tx_null as N, numpy as np
H = os.path.expanduser('~/.cache/mt-tx/busair-5'); R = json.load(open(H + '/runs.json')); x = R[0]; print(x['name'])
for b in ('2', '8'):
    if not os.path.exists(f'{H}/rx{b}.u64'): continue
    r = N.Recording(f'{H}/rx{b}'); r.n = int(np.searchsorted(r.t, x['t1'] + .1)); r.t = r.t[:r.n]; P = N.measure(r, x['t0'], 5); print('receiver', b, 'powers', N.db(np.array(P)).round(1), 'left I %+.2f Q %+.2f, size %.2f' % N.solve(P))
