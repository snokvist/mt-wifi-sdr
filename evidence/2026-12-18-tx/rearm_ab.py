# mt-wifi-sdr evidence (FINDINGS "TX"): is arming TX again every 13 ms still needed, now that the MAC receiver is off during a burst?
#   sudo python3 -I rearm_ab.py RXTEST OUTDIR LONG.cs16 PAIRS LONG_S SHORTS SHORT_S    TRANSMITS: 5805 MHz, lowest power, owner-approved tests only
#   python3 -I rearm_ab.py eval OUTDIR                                                 time on air and off spells of every burst
# Needs a test build in which debugfs dplay_rearm = ffffffff holds for a burst (never arm again). PAIRS long bursts with / without, order ABBA, then SHORTS short ones
# without. An RST_CTRL pulse right before each one wakes the receiver. Records with the 8812BU on bus 8; stops at the first error.
import importlib.util, json, os, re, signal, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1] == 'eval':
    import numpy as np
    out = sys.argv[2]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; dt = 256 / fs
    ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800; R = []
    for c in B:
        a, b = np.searchsorted(ix['t'], [c['t0'] - 0.02, c['t1'] + 0.03]); L = []
        for k in range(a, b, 64): x = np.asarray(w[k * nb:min(b, k + 64) * nb]); L.append((s12(x).astype('f4') ** 2 + s12(x >> 12).astype('f4') ** 2).reshape(-1, 256).mean(1))
        R.append((10 * np.log10(np.concatenate(L) + 1e-3), int((np.diff(ix['seq'][a:b].astype(np.int64)) - 1).sum())))
    lv = np.median([np.percentile(L, 60) for L, _ in R]); tot = {}                   # one level for all bursts: a silent one can't set its own
    for i, (c, (L, lost)) in enumerate(zip(B, R)):
        g = L > lv - 8; e = np.flatnonzero(np.diff(np.r_[0, g.astype(np.int8), 0])); up, dn = e[::2], e[1::2]; span = (dn[-1] - up[0]) * dt if len(up) else 0; off = [(y - x) * dt for x, y in zip(dn[:-1], up[1:])]; long = [d for d in off if d > 77e-6]
        miss = c['us'] / 1e6 - span; bad = len(long) + (miss > 1e-3); t = tot.setdefault(c['name'], [0, 0, 0, 0.]); t[0] += 1; t[1] += bad > 0; t[2] += len(off) - len(long); t[3] += span
        print(f"{i:2d} {c['name']:20s} on air {span:.4f} of {c['us'] / 1e6:.4f} s; {len(off) - len(long)} short dips; {len(long)} dropouts {[round(d * 1e3, 2) for d in long[:8]]} ms; {re.search(r'restarts [0-9]+', c['log'])[0]}; recorder lost {lost}")
    for n, t in tot.items(): print(f'{n}: {t[0]} bursts, {t[3]:.1f} s on air, {t[1]} with a dropout or cut short, {t[2]} short dips')
    sys.exit()
rxt, out, f, n, ls, ns, ss = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5]), int(sys.argv[6]), float(sys.argv[7]); assert ls <= 7.8 and ss <= 7.8 and 2 * n * ls + ns * ss <= 120
sp = importlib.util.spec_from_file_location('sdr_tx', HERE + '/../../tools/sdr_tx.py'); tx = importlib.util.module_from_spec(sp); sp.loader.exec_module(tx); RATE = 5e6; D = '/sys/kernel/debug/mt7921_sdr/'
data = open(f, 'rb').read(); assert len(data) >= int(RATE * ls) * 4; ph = os.open(D + 'phy', os.O_RDWR)
def op(a, clr=0, st=0): os.write(ph, f'{a:x} {clr:x} {st:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
plan = [(k % 4 in (0, 3), ls) for k in range(2 * n)] + [(False, ss)] * ns; arb = op(0x820e3000); assert not arb & 0x200
p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', str(round(sum(s + 0.8 for _, s in plan) + 15)), '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok = threading.Event(); threading.Thread(target=lambda: [ok.set() for ln in p.stdout if '"streaming"' in ln], daemon=True).start(); done = []; rc = 0
if not ok.wait(15): p.kill(); sys.exit('receiver not streaming')
try:
    for k, (arm, s) in enumerate(plan):
        time.sleep(0.2)
        if p.poll() is not None: print('recording over before burst', k); rc = 1; break
        open(D + 'dplay_rearm', 'w').write('0' if arm else '4294967295'); op(0x83080014, 0xffffffff, 0x38048); op(0x83080014, 0xffffffff, 0)
        t0 = time.time(); r = tx.burst(data[:int(RATE * s) * 4], RATE); t1 = time.time(); log = ' '.join(f'{x} {y}' for x, y in r.items())
        done.append(dict(name=f"bench {s:g} s {'armed' if arm else 'not armed'}", arm=arm, rate=RATE, t0=t0, t1=t1, us=r['us'], played=r['played'], end=r['end'], log=log)); print(k, done[-1]['name'], log, flush=True)
        if r['errno'] or r['end'] != 1 or op(0x820e3000) != arb: print('stopped: error, or ARB_SCR not back'); rc = 1; break
finally:
    if p.poll() is None: p.send_signal(signal.SIGINT)
    p.wait(timeout=120); json.dump(done, open(out + '/bursts.json', 'w'))
sys.exit(rc)
