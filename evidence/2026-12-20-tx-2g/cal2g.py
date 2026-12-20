# mt-wifi-sdr evidence: the carrier null and the I/Q correction at 2.4 GHz, found from one 1.8 s tone at 2437 MHz, then used for a 2 s test signal (tone + bench.py frames) at 2437, 2422 and
# 2452 MHz. 5 MS/s, gain 0, TX filter set; about 8 s on air. The corrections are added to the samples, on top of what the driver does: the 5805 MHz values when cal2g.txt was made, since then those found here. Receivers and evaluation as in chair.py.
#   sudo DRY=1 python3 -I cal2g.py send RXTEST OUTDIR DATA5.cs16 TOOLS_DIR     nothing on air: SDR mode up WITHOUT SDR_TX, tx_dry=Y
#   sudo python3 -I cal2g.py send ...                                           TRANSMITS once. Needs the owner's OK each time.
#   ... cal2g.py check ...                                                      the same signal at 2437 and 5805 MHz, 2 s each, with the driver's own corrections only (DRY=1 as above, else it TRANSMITS)
#   HALF=1 with check: another 2 s at 5805 MHz with the second TX filter's main tap halved in all 9 groups. Tone -6 dB: I and Q both go through it; -2.5 dB and an image at -9.5: only one; no change: neither
#   python3 -I cal2g.py eval OUTDIR | sim
import importlib.util, json, os, signal, subprocess, sys, threading, time
import numpy as np
def load(p):
    s = importlib.util.spec_from_file_location('m', p); m = importlib.util.module_from_spec(s); a, sys.argv = sys.argv, ['x']
    try: s.loader.exec_module(m)
    except (SystemExit, IndexError): pass
    sys.argv = a; return m
C = load(os.path.dirname(os.path.abspath(__file__)) + '/../2026-12-20-tx-channels/chair.py'); A, RATE, DBG, db = C.A, C.RATE, C.DBG, C.db
SEG, STEP, GA = 1000000, 64, .08                                 # samples a setting; DAC steps; gain and cross term
SETS = [(0, 0, 0, 0), (STEP, 0, 0, 0), (-STEP, 0, 0, 0), (0, STEP, 0, 0), (0, -STEP, 0, 0), (0, 0, GA, 0), (0, 0, -GA, 0), (0, 0, 0, GA), (0, 0, 0, -GA)]
def apply(x, c):
    """int16 I/Q bytes with the correction c = (dI, dQ in DAC steps, gain, cross) added: Q' = (1 + gain) Q + cross I"""
    v = np.frombuffer(x, '<i2').astype(np.float64); i, q = v[0::2], v[1::2]; q = (1 + c[2]) * q + c[3] * i; m = max(abs(i).max(), abs(q).max()); k = min(1, (32700 - 64 * max(abs(c[0]), abs(c[1]))) / m)
    return np.round(np.stack([k * i + 64 * c[0], k * q + 64 * c[1]], 1)).astype('<i2').tobytes()
def calsignal(): t = np.arange(SEG) / RATE; x = np.round(.3 * 32767 * np.stack([np.cos(2e6 * np.pi * t), np.sin(2e6 * np.pi * t)], 1)).astype('<i2').tobytes(); return b''.join(apply(x, s) for s in SETS)
def lines(z):
    """carrier, image and tone power; z: rows, 20 MS/s, the channel at +5 MHz"""
    f, p = C.spectrum(z, 20e6); pk = lambda x, w: p[np.abs(f - x) < w].max(); m = np.abs(f - 6e6) < 150e3; ft = f[m][p[m].argmax()]; l = pk(ft, 8e3); return pk(ft - 1e6, 8e3), pk(ft - 2e6, 8e3), l
def solve(M):
    """The correction (dI, dQ, gain, cross) and how well the fits agree. The modulator sends I + j w Q + leak, w = 1 for a perfect one: the image is |1 - w (1 + gain - j cross)|^2 / 4, the carrier
    |dI + j w dQ + leak|^2. Both are parabolas with a lowest point; the first one's gives w for the second."""
    def low(x, y, p):
        s = max(abs(x).max(), abs(y).max()); x, y = x / s, y / s; a, b, c, d = np.linalg.lstsq(np.stack([x * x + y * y, x, y, np.ones(len(x))], 1), p, rcond=None)[0]
        return (-b / 2 / a * s, -c / 2 / a * s, float(np.sqrt(np.mean((a * (x * x + y * y) + b * x + c * y + d - p) ** 2)) / a)) if a > 0 else (np.nan,) * 3
    Z = np.array(SETS); M = np.array(M) / M[0][2]; n = (Z[:, 0] == 0) & (Z[:, 1] == 0); g, x, r1 = low(Z[n, 2], Z[n, 3], M[n, 1])
    if not np.isfinite(g): return [np.nan] * 4, [r1, r1]
    w = 1 / (1 + g - 1j * x)
    n = (Z[:, 2] == 0) & (Z[:, 3] == 0); q = Z[n, 0] + 1j * w * Z[n, 1]; u, v, r0 = low(q.real, q.imag, M[n, 0]); dq = v / w.real; return [float(k) for k in (u + w.imag * dq, dq, g, x)], [r0, r1]
def good(M, c, rms, floor):
    """floor: the strongest line near the channel before the transmission, dBFS"""
    l = db(np.array(M)[:, 2] / 2048 ** 2); return bool(l.min() > floor + 25 and np.ptp(l) < 2 and np.all(np.isfinite(c)) and max(abs(c[0]), abs(c[1])) < 300 and max(abs(c[2]), abs(c[3])) < .25 and max(rms) < .3)
def segments(O, t1):
    """the lines for every setting, from a recording of calsignal() that ended at t1"""
    r = C.Any(O + '/bus8'); on = t1 - len(SETS) * SEG / RATE - .01; return [lines(r.rows(on + (k + .25) * SEG / RATE, on + (k + .8) * SEG / RATE)) for k in range(len(SETS))]
def send(check=False):
    RXT, OUT, DATA, TOOLS = sys.argv[2:6]; T = load(TOOLS + '/sdr_tx.py'); dry = os.environ.get('DRY') == '1'; test = C.signal_(DATA); cal = calsignal(); assert len(cal) == 4 * len(SETS) * SEG and len(test) == 40000000
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry: sys.exit('SDR_TX is not as it should be')
    if dry: open(DBG + 'tx_dry', 'w').write('Y')
    say = lambda *a: print(time.strftime('%T'), *a, flush=True); P = []; R = []; corr = None; rc = 1; second = []
    try:
        for ch in (2437, 5805) if check else (2437, 2422, 2452):
            O = f'{OUT}/{ch}'; os.makedirs(O); P = []; up = set()
            def follow(n, p):
                for l in p.stdout:
                    if '"streaming"' in l: up.add(n)
            for n, ex in (('bus8', ['--bus', '8', '--rate', '2']), ('bus1', ['--bus', '1', '--rate', '1', '--gapped'])):
                p = subprocess.Popen([RXT, '--pid', '0xb812', *ex, '--port', '1', '--freq', str((ch - 5) * 1000000), '--gain', '0', '--seconds', '30', '--rec', f'{O}/{n}', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); P.append(p); threading.Thread(target=follow, args=(n, p), daemon=True).start()
            t = time.time()
            while len(up) < 2:
                if time.time() > t + 10 or any(p.poll() is not None for p in P): raise RuntimeError(f'{ch}: receivers: only {up}')
                time.sleep(.02)
            def level():
                t = time.time(); r = A.Rec(O); e = t + 4
                while (not len(r.t) or r.t[-1] < t + .5) and time.time() < e: time.sleep(.05); r = A.Rec(O)
                if r.t[-1] < t + .5: raise RuntimeError(f'{ch}: recording stands still')
                return C.steady(r, t, t + .5)
            base = min((level() for _ in range(2)), key=lambda l: l[1])
            def play(name, x):
                f = C.phy(0x8300d034), C.phy(0x8300d044)
                if f != (0x80, 0x100) or open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('filter or tx_dry not as it should be')
                t0 = time.time(); r = T.burst(x, RATE, mhz=ch); t1 = time.time(); R.append(dict(name=name, ch=ch, t0=t0, t1=t1, res=r)); time.sleep(.3)
                for k in range(3):                               # (others may send there for a moment)
                    l = level()
                    if l[1] < base[1] + 6: break
                say(f'{ch} MHz, {name}: {r}; afterwards {l[0]:.1f} dBFS, strongest line {l[1]:.1f} (before: {base[0]:.1f}, {base[1]:.1f})')
                if r['played'] != len(x) // 4 or r['end'] != 1 or r['errno']: raise RuntimeError('not as it should be')
                if l[1] >= base[1] + 6: raise RuntimeError(f'{ch} MHz not quiet')
                return t1
            if corr is None and not check:
                M = segments(O, play('settings', cal)); corr, rms = solve(M); ok = good(M, corr, rms, base[1]); R[-1].update(lines=M, corr=corr, rms=rms, usable=ok); say('tone', np.round(db(np.array(M)[:, 2] / 2048 ** 2), 1).tolist(), 'dBFS; correction', np.round(corr, 3).tolist(), 'fit', np.round(rms, 3).tolist(), 'usable' if ok else 'NOT usable')
                if dry:                                          # (there is nothing to measure)
                    if ok: raise RuntimeError('noise taken for a result')
                    corr = [10., -10., .01, .01]
                elif not ok: raise RuntimeError('no usable correction')
            play('driver', test) if check else play('corrected', apply(test, corr))
            if check and ch == 5805 and os.environ.get('HALF') == '1':
                W = [0x830076bc + 4 * k for k in range(72)]
                if [C.phy(a) for a in W] != [0x10000000 * (k % 8 == 3) for k in range(72)]: raise RuntimeError('second filter not as found before')
                second = W[3::8]
                for a in second: C.phy(a, 0x3fff0000, 0x08000000)
                if any(C.phy(a) != 0x08000000 for a in second): raise RuntimeError('second filter does not take the values')
                play('second filter at half', test)
                if any(C.phy(a) != 0x08000000 for a in second): raise RuntimeError('second filter changed during the burst')
            for p in P: p.send_signal(signal.SIGINT)
            for p in P: p.wait(10)
        rc = 0
    except Exception as e: say('STOPPED:', repr(e))
    finally:
        for a in second: C.phy(a, 0x3fff0000, 0x10000000)
        if any(C.phy(a) != 0x10000000 for a in second): say('SECOND FILTER NOT BACK'); rc = 1
        for p in P:
            if p.poll() is None: p.terminate()
        json.dump(R, open(OUT + '/runs.json', 'w'), default=float)
    sys.exit(rc)
def ev():
    for x in json.load(open(sys.argv[2] + '/runs.json')):
        O = f"{sys.argv[2]}/{x['ch']}"
        if x['name'] == 'settings':
            M = segments(O, x['t1']); c, rms = solve(M)
            for s, m in zip(SETS, M): print(f'{s}: carrier {db(m[0] / m[2]):.1f}, image {db(m[1] / m[2]):.1f} dB')
            print(f'correction: carrier {c[0]:+.1f}, {c[1]:+.1f} steps; Q gain {1 + c[2]:.4f}, cross {c[3]:+.4f}; fit {rms}')
            print(f'for a driver that used the 5805 MHz values: null ({-1024 + c[0]:.1f}, {-2 + .96 * c[1] + .01 * c[0]:.1f}); Q = {.96 * (1 + c[2]):.4f} Q {.96 * c[3] + .01:+.4f} I'); continue
        r8, r1 = C.Any(O + '/bus8'), C.Any(O + '/bus1'); on = x['t1'] - 2.01; i, j = np.searchsorted(r8.t, [on + .85, on + 1.85]); z = A.Rec.z(r8, i, min(j, i + 1200)); d = np.diff(r8.ix['seq'][i:j].astype(np.int64))
        print(f"{x['ch']} MHz, {x['name']}: {C.tone(r8.rows(on + .15, on + .6), r1.rows(on + .15, on + .6), x['ch'])}; {C.quality(z, x['ch'] * 1e6)}; breaks {int((d != 1).sum())}", flush=True)
def sim():
    rng = np.random.default_rng(1); t = np.arange(8192 * 60) / 20e6
    for c0, (gq, th) in (((23, -41), (1.03, -.02)), ((-180, 120), (.9, .06)), ((0, 0), (1, 0))):      # a made-up modulator: leak in DAC steps, Q gain and angle
        def rx(s): x = 154 * np.exp(2e6j * np.pi * t); q = (1 + s[2]) * x.imag + s[3] * x.real; y = x.real + s[0] + c0[0] + 1j * np.exp(1j * th) * gq * (q + s[1] + c0[1]); return (y * np.exp(2j * np.pi * 5.009e6 * t) + rng.normal(0, 2, len(t)) + 1j * rng.normal(0, 2, len(t))).reshape(60, -1)
        M = [lines(rx(s)) for s in SETS]; c, rms = solve(M); l, l0 = (db(np.array(m[:2]) / m[2]) for m in (lines(rx(c)), lines(rx(SETS[0])))); print(f'leak {c0}, Q gain {gq}, angle {th}: found {np.round(c, 3).tolist()}, fit {np.round(rms, 3).tolist()}, usable {good(M, c, rms, -95)}; carrier {l0[0]:.0f} -> {l[0]:.0f} dB, image {l0[1]:.0f} -> {l[1]:.0f} dB')
dict(send=send, check=lambda: send(True), eval=ev, sim=sim)[sys.argv[1]]()
