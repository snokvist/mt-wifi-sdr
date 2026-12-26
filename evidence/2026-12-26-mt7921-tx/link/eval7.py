# session7.sh's results.   python3 -I eval7.py OUTDIR
import json, os, sys; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import numpy as np, mix7
o = sys.argv[1]; SECS = float(sys.argv[2]) if len(sys.argv) > 2 else 2.5
def frames(p):
    for l in open(p):
        i = l.find('{"ev":"rx.frame"')
        if i >= 0:
            try: yield json.loads(l[i:])
            except ValueError: pass
def table(p, steps, name):
    A = {}; bad = {}; last = -1; tot = 0
    for e in frames(p):
        tot += 1; b = bytes.fromhex(e['body']); k = int.from_bytes(b[:4], 'little'); s, i = divmod(k, 100000)
        if e['crc'] == 0 and s in steps and i < SECS * 100 and b[:len(b) - 4] == mix7.body(s, i): A.setdefault((s, *mix7.KIND[i % 9]), {})[i] = e
    print(name, '-', tot, 'frames in the log'); N = int(SECS * 100)
    for s in steps:
        E = [e for k, v in A.items() if k[0] == s for e in v.values()]
        if not E: print(f'  step {steps[s]}: nothing'); continue
        m = lambda f: '/'.join(f'{x:.0f}' for x in np.median([e[f] for e in E], 0)); print(f'  strength {steps[s]}: rssi {m("rssi")}, snr {m("snr")}, evm {np.median([e["evm"][0] for e in E]):.0f}, offset {np.median([e["cfo"] for e in E]) * .61:+.0f} kHz | ' + ', '.join(f'{q} {n}: {len(A.get((s, q, n), {}))}/{sum(mix7.KIND[i % 9] == (q, n) for i in range(N))}' for n in (100, 1500) for q in ('qpsk12', 'qam12', 'qam34')))
R = json.load(open(o + '/far/far7.json')); f = lambda x: '-' if x is None else f'{x:.1f}'
for a in R: print(f'  the MT7921 beside itself, strength {a["power"]}: level {f(a["level"])} dBFS, beside the band {f(a["beside"])} (idle {f(a["beside_idle"])}), between packets {f(a["idle"])}; carrier line before/after {f(a["before"])}/{f(a["after"])}; {a["res"]}')
table(o + '/chip.log', {i: a.get('what', a['power']) for i, a in enumerate(R)}, 'MT7921 -> this PC')
if os.path.exists(o + '/far/b/chip.log'): table(o + '/far/b/chip.log', {9: 0}, 'MT7922 -> Radxa')
