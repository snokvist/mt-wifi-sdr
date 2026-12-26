# link5.py's results: both directions.   python3 -I eval5.py OUTDIR
import json, random, sys, numpy as np
o = sys.argv[1]; J = json.load(open(o + '/run.json')); F = json.load(open(o + '/far/sent.json')); M = json.load(open(o + '/mix.json')); T0 = J['t00']; U = 78.125 / 128; pc = lambda u: u + J['k0'] + (J['k1'] - J['k0']) * (u - J['a2']) / (J['b2'] - J['a2'])          # the Radxa's clock -> this PC's
def frames(p, clock=lambda u: u):
    for l in open(p):
        s, _, j = l.partition(' ')
        if j.startswith('{"ev":"rx.frame"'): e = json.loads(j); yield clock(float(s)), e
q = lambda x, p: float(np.percentile(x, p)) if len(x) else float('nan')
# this PC -> Radxa
S = {k: (t, n) for k, (t, n, _) in enumerate(M)}; got = {}; bad = 0; rep = 0; C = []; snr = []; rs = []
for t, e in frames(o + '/far/chip.log', pc):
    if e['crc']: bad += 1; continue
    b = bytes.fromhex(e['body']); k = int.from_bytes(b[:4], 'little'); C.append((t - T0, e['cfo'] * U)); snr.append(e['snr']); rs.append(e['rssi'])
    if b[4:8] == b'FREQ' and k >= 0xf0000000: rep += 1
    elif k in S: got.setdefault(k, t)
def line(name, S, got, C, bad, snr, rs, split=None):
    if split and got:
        for n in (100, 1500):
            print(f'   {n} bytes: {sum(M[k][1] == n for k in got)} of {sum(M[k][1] == n for k in S)}')
            for w, p in (('low load', (0, 2)), ('high load', (1, 3))): d = [1e3 * (got[k] - S[k][0]) for k in got if M[k][1] == n and M[k][2] in p]; print(f'   {n} bytes at {w}: delay median {q(d, 50):.1f}, 99 % {q(d, 99):.1f}, worst {max(d):.1f} ms')
    miss = [k for k in S if k not in got]; d = [1e3 * (got[k] - S[k][0]) for k in got]; C = np.array(C or [(0, float('nan'))]); late = C[C[:, 0] > 8, 1]
    print(f'{name}: {len(got)} of {len(S)} packets, {bad} damaged; delay median {q(d, 50):.1f}, 99 % {q(d, 99):.1f} ms; SNR {np.median(snr, 0) if snr else "-"}, rssi {np.median(rs, 0) if rs else "-"}; its frequency error after 8 s: {np.min(late) if len(late) else float("nan"):+.1f} to {np.max(late) if len(late) else float("nan"):+.1f} kHz')
    if miss and got: h = np.histogram([S[k][0] - T0 for k in miss], np.arange(0, 32, 2))[0]; print('   lost by 2 s:', h.tolist())
line('this PC -> Radxa (5825 MHz)', S, got, C, bad, snr, rs, True); print(f'   our reports about the Radxa that arrived there: {rep} of {len(J["own"])}')
# Radxa -> this PC
S2 = {k: (pc(t), f) for t, k, f, _ in F['sent']}; got2 = {}; bad = 0; C = []; snr = []; rs = []
for t, e in frames(o + '/chip.log'):
    if e['crc']: bad += 1; continue
    b = bytes.fromhex(e['body']); k = int.from_bytes(b[:4], 'little'); C.append((t - T0, e['cfo'] * U)); snr.append(e['snr']); rs.append(e['rssi'])
    if k in S2: got2.setdefault(k, t)
if 'alone' in J:
    a0, a1, a2, a3 = J['alone']; part = lambda x, y: {k: v for k, v in S2.items() if x <= v[0] < y}; c = lambda P: f'{sum(k in got2 for k in P)} of {len(P)}'
    print(f'Radxa -> this PC, the Radxa alone: {c(part(a1 + .2, a2))}; both sending: {c(part(a3 + .3, 1e12))}'); cc = [v for u, v in C if u + T0 < a2]; print(f'   its frequency error while alone: {min(cc):+.1f} to {max(cc):+.1f} kHz') if cc else None; S2 = part(a3 + .3, 1e12); got2 = {k: v for k, v in got2.items() if k in S2}
line('Radxa -> this PC (5745 MHz)', S2, got2, C, bad, snr, rs)
for nm, ks in (('reports, 100 bytes QPSK 1/2', (0,)), ('1500 bytes ' + F.get('rmcs', ''), (1, 3)), ('100 bytes ' + F.get('rmcs', ''), (2, 4))):
    P = [k for k in S2 if k % 5 in ks]; d = [1e3 * (got2[k] - S2[k][0]) for k in P if k in got2]; print(f'   {nm}: {len(d)} of {len(P)}, delay median {q(d, 50):.1f}, 99 % {q(d, 99):.1f}, worst {max(d or [float("nan")]):.1f} ms')
for n in (100, 1500): c_ = [1e3 * t for t, m in F.get('computing', []) if m == n]; print(f'   the Radxa computes a packet of {n} bytes in {q(c_, 50):.1f} ms, 99 % {q(c_, 99):.1f}')
print('   Radxa\'s card:', F['res'])
g = [(float(l.split()[0]) - T0, float(l.split()[4])) for l in open(o + '/gnu.log') if ' shift ' in l]; f = [(pc(t) - T0, s) for t, _, s, _ in F['sent']]; at = lambda x, t: ([v for u, v in x if u <= t] or [float('nan')])[-1]
print('   s:  shift here / there, kHz: ' + '  '.join(f'{t}: {at(g, t):+.0f}/{at(f, t):+.0f}' for t in (0.2, 2, 4, 6, 10, 15, 20, 25, 30))); w = lambda R: [round(r[1]['khz'], 1) for r in R][:: max(1, len(R) // 12)]
print('   reports, kHz: about us', w(J['reports']), ' about the Radxa', w(J['own']))
