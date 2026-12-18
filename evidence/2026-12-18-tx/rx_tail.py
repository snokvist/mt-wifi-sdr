# mt-wifi-sdr evidence (FINDINGS "TX"): how long does the MAC receiver stay awake after a burst?   sudo python3 -I rx_tail.py OUT.json FILE.cs16 ROUNDS
# TRANSMITS: 5805 MHz, lowest power, 0.05 s bursts, owner-approved tests only. A burst, an RST_CTRL pulse alone or nothing, in turn; then 0x8308102c and 0x83080064 are read for 1 s.
# Awake: 0x8308102c moved or 0x83080064 is not 4003fff. Gap: the longest quiet time between two such reads.
import importlib.util, json, os, sys, time
import numpy as np
R = os.environ.get('REPO', os.path.dirname(os.path.abspath(__file__)) + '/../..'); sp = importlib.util.spec_from_file_location('t', R + '/tools/sdr_tx.py'); T = importlib.util.module_from_spec(sp); sp.loader.exec_module(T)
ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def pulse(): op(0x83080014, 0xffffffff, 0x38048); op(0x83080014, 0xffffffff, 0)
data = open(sys.argv[2], 'rb').read(250000 * 4); out = []; W = ('burst', 'pulse', 'nothing')
def burst():
    r = T.burst(data, 5e6); assert not r['errno'] and r['end'] == 1, r
burst(); time.sleep(1)
for k in range(int(sys.argv[3])):
    for j in range(3):
        n = W[(j + k) % 3]; {'burst': burst, 'pulse': pulse, 'nothing': lambda: None}[n](); t0 = time.monotonic(); last = op(0x8308102c); act = []
        while (t := time.monotonic() - t0) < 1:
            c, s = op(0x8308102c), op(0x83080064)
            if c != last or s != 0x4003fff: act.append(t * 1e3)
            last = c
        out.append(dict(what=n, n=len(act), last=act[-1] if act else 0, gaps=sorted(np.diff([0] + act).tolist())[-3:]))
json.dump(out, open(sys.argv[1], 'w'))
for n in W:
    q = [o for o in out if o['what'] == n]; l = sorted(o['last'] for o in q); g = sorted(o['gaps'][-1] for o in q if o['gaps']); print(f"{n:8s}: {len(q)} times, awake in {sum(o['n'] > 3 for o in q)}; last sign, ms: median {np.median(l):.0f}, the ten latest {[round(x) for x in l[-10:]]}; longest quiet gap before it, ms: median {np.median(g) if g else 0:.1f}, the ten longest {[round(x, 1) for x in g[-10:]]}")
