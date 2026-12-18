# mt-wifi-sdr evidence (FINDINGS "TX"): catch the transmitter switching itself off and find a remedy (mt_tone.py --watch).
#   sudo python3 -I watch.py RXTEST OUTDIR MAX_BURSTS EVENTS [HOLD]      then, offline: python3 -I watch.py eval OUTDIR
import glob, json, os, signal, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1] == 'eval':
    out = sys.argv[2]; d1, d2 = json.load(open(out + '/on.json')) if os.path.exists(out + '/on.json') else ({}, {}); steady = {k for k in d1 if d2.get(k) == d1[k]}; ev = [json.load(open(f)) for f in sorted(glob.glob(out + '/event-*.json'))]
    print(f'{len(d1)} registers read twice with the carrier on, {len(steady)} steady'); sets = []
    for i, e in enumerate(ev):
        df = {k: v for k, v in e['regs'].items() if k in steady and v != d1[k]}; sets.append(set(df)) if e['regs'] else None
        print(f"event {i}: {e['after_on']:.2f} s after the start; tried {e['tried']}; back after: {e['won']}; {len(df)} of {len(e['regs'])} registers differ from carrier-on: " + ', '.join(f'{k} {d1[k]:08x}->{v:08x}' for k, v in list(df.items())[:25]))
    if len(sets) > 1: print('differ in every event:', sorted(set.intersection(*sets)))
    sys.exit()
if sys.argv[1] == 'separate':                             # PHY register bits that differ between every carrier-on and every carrier-off dump
    out = sys.argv[2]; on = [json.load(open(f)) for f in glob.glob(out + '/on-*.json')]; off = [e['regs'] for f in glob.glob(out + '/event-*.json') if (e := json.load(open(f)))['regs']]
    print(f'{len(on)} dumps with the carrier on, {len(off)} with it off'); hits = []
    for k in on[0] if on and off else []:
        a1 = a0 = b1 = b0 = 0xffffffff
        for d in on: a1 &= d[k]; a0 &= ~d[k] & 0xffffffff
        for d in off: b1 &= d[k]; b0 &= ~d[k] & 0xffffffff
        m = a1 & b0 | a0 & b1
        if m: hits.append(k); print(f'  {k} mask {m:08x}: on {on[0][k] & m:08x}, off {off[0][k] & m:08x}   (values on {sorted({f"{d[k]:08x}" for d in on})[:4]}, off {sorted({f"{d[k]:08x}" for d in off})[:4]})')
    print(len(hits), 'registers separate on from off'); sys.exit()
if sys.argv[1] == 'compare':
    import re
    import numpy as np
    from scipy.signal import firwin, fftconvolve
    out = sys.argv[2]; L = open(out + '/log.txt').read().splitlines(); v = None; n = {}; ev = {}; won = {}; regs = {'on': {}, 'off': {}}; tog = []
    for l in L:
        if l.startswith('values '): v = l.split()[1]; n[v] = n.get(v, 0) + 1
        m = re.search(r'status (on |off)? ?(rf.*?)(;|$)', l)
        if m:
            w = 'off' if 'EVENT' in l or m[1] == 'off' else 'on'
            for k, x in re.findall(r'(rf\w+)=(\w+)', m[2]): regs[w].setdefault(k, {}).setdefault(x, 0); regs[w][k][x] += 1
        if 'carrier off' in l: ev.setdefault(v, []).append(float(re.search(r'off ([\d.]+) s', l)[1]))
        m = re.search(r'tried (\[.*\]), back after: (.*)', l)
        if m: won[m[2]] = won.get(m[2], 0) + 1
        if l.endswith(' toggle'): tog.append((float(l.split()[0]), v))
    for k in n: print(f'{k}: {n[k]} bursts, {len(ev.get(k, []))} drops, s after the start: {ev.get(k, [])}')
    print('brought back by:', won); good = []
    for k in regs['on']:
        a, b = regs['on'][k], regs['off'].get(k, {}); sep = bool(b) and not set(a) & set(b); print(f'  {k}: carrier on {a}; off {b}{"   SEPARATES" if sep else ""}'); good += [k] if sep else []
    pre = out + '/bus8'; nb, fs = 8192, 20e6; ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
    s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64)); lp = firwin(201, 4e5, fs=fs); R = {}
    for t, v in tog:
        k = int(np.searchsorted(T, t)) - 12; x = np.asarray(w[k * nb:(k + 40) * nb]); z = s12(x) + 1j * s12(x >> 12); c = np.abs(fftconvolve((z - z.mean()) * np.exp(-2j * np.pi * 0.25 * np.arange(len(z))), lp, 'same')); lv = 20 * np.log10(np.median(c[:20000]) + 1e-9); R.setdefault(v, []).append((np.sum(c < np.median(c[:20000]) / 2) / fs * 1e6, lv))
    for v, r in R.items(): print(f'toggling d4 on a live carrier ({v}): {len(r)} times, carrier below half for {np.median([x[0] for x in r]):.1f} us (max {max(x[0] for x in r):.1f}); carrier level {np.median([x[1] for x in r]):.1f} dB')
    open(out + '/ok', 'w').write('rf160' if 'rf160' in good else ''); sys.exit()
rxt, out, nmax, want = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]); hold = sys.argv[5] if len(sys.argv) > 5 else '7.5'
p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', str(round(nmax * (float(hold) + 0.5)) + 5), '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for ln in p.stdout:
    if '"streaming"' in ln: break
threading.Thread(target=p.stdout.read, daemon=True).start(); rc = 0; n = lambda: len(glob.glob(out + '/event-*.json'))
with open(out + '/log.txt', 'w') as f:
    for i in range(nmax):
        if p.poll() is not None: print('the receiver stopped before burst', i); rc = 1; break
        r = subprocess.run([sys.executable, '-I', HERE + '/mt_tone.py', '--hold', hold, '--dc', '-512,-2', '--watch', out, '--d4', ('ours', 'vendor')[i % 2]], capture_output=True, text=True, timeout=30); f.write(r.stdout); f.flush()
        if r.returncode or 'restored' not in r.stdout or 'MISMATCH' in r.stdout: print('burst', i, 'FAILED', r.stdout[-300:], r.stderr[-500:]); rc = 1; break
        if n() >= want: break
print(f'{i + 1} bursts, {n()} events'); p.send_signal(signal.SIGINT)
try: p.wait(timeout=20)
except subprocess.TimeoutExpired: p.kill()
sys.exit(rc)
