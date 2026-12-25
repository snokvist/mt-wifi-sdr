# Is a faster stream over a faster bus any good on air? 5805 MHz, chain 0, gain 0 (the lowest), two RTL8812BUs (USB 3) at 5800 MHz, 20 MS/s without a gap.
# TRANSMITS the bursts of SETS, 2 s each: set 1 was the first test, 2 (default) the one after the loop was changed. Needs the owner's OK each time.
#   sudo [DRY=1] python3 -I air.py send REPO TOOLS_DIR RXTEST BUS,BUS OUTDIR    SDR mode up with SDR_TX=1 (DRY=1: without it), driver with stream.patch
#   python3 -I air.py eval REPO OUTDIR | sim REPO
# A burst: 0.5 s tone at +1 MHz, then 1.5 s of bench.py's numbered frames at the burst's own rate. PACE, CHUNK: the feeder's settings.
import fcntl, importlib.util, json, os, signal, struct, subprocess, sys, threading, time
import numpy as np
def load(n, p): s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
REPO = sys.argv[2]; B = load('bench', REPO + '/evidence/2026-12-18-tx/bench.py'); DBG = '/sys/kernel/debug/mt7921_sdr/'; BUS = 0x81026004
NARROW = 7.5e6 + 1       # 7.5 MS/s, but the signal of 5 MS/s: 3.1 MHz wide, 3 samples a symbol
N16, N25 = 7.5e6 + 2, 7.5e6 + 3      # the same for the signal of 2.5 MS/s (1.6 MHz wide) and for one 2.5 MHz wide
BASE = {NARROW: 5e6, N16: 2.5e6, N25: 4e6}; CAL = 16      # CAL: the offsets of the calibration, DAC steps
SETS = {'1': [('5 MS/s, bus 160', 4, 5e6), ('5 MS/s, bus 320', 1, 5e6), ('6.5 MS/s, bus 320', 1, 6.5e6), ('7.5 MS/s, bus 320', 1, 7.5e6)],
        '2': [('5 MS/s, bus 160, first', 4, 5e6), ('5 MS/s, bus 320, first', 1, 5e6), ('5 MS/s, bus 160, again', 4, 5e6), ('5 MS/s, bus 320, again', 1, 5e6), ('7.5 MS/s, bus 320', 1, 7.5e6), ('7.5 MS/s, bus 320, 3.1 MHz wide', 1, NARROW)],
        '3': [('5 MS/s, bus 320', 1, 5e6), ('7.5 MS/s, bus 320', 1, 7.5e6), ('7.5 MS/s, bus 320, 3.1 MHz wide', 1, NARROW), ('5.12 MS/s, bus 320', 1, 5.12e6)],
        '4': [('calibration', 1, 5e6), ('2.5 MS/s, 1.6 MHz wide', 1, 2.5e6), ('7.5 MS/s, 1.6 MHz wide', 1, N16), ('7.5 MS/s, 2.5 MHz wide', 1, N25)]}      # under 8 s each, to look at
LONG = os.environ.get('SET') in ('3', '4'); RUNS = SETS[os.environ.get('SET', '2')]; NULL = eval(os.environ.get('NULL_IQ', '(0, 0)'))   # NULL_IQ: added to all samples, DAC steps: takes the carrier off; a calibration corrects it
_true = B.true; B.true = lambda r: _true(7.5e6) * BASE[r] / 7.5e6 if r in BASE else _true(r); base = lambda r: BASE.get(r, r); sent = lambda r: 7.5e6 if r in BASE else r; NB, FS = 8192, 20e6
DT = [('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]; db = lambda p: 10 * np.log10(np.maximum(p, 1e-15)); s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
class Rec:
    def __init__(s, out, b): s.ix = np.fromfile(f'{out}/rx{b}.banks', DT); s.w = np.memmap(f'{out}/rx{b}.u64', '<u8', mode='r'); s.n = min(len(s.ix), len(s.w) // NB); s.t = s.ix['t'][:s.n]
    def z(s, i, j): x = np.asarray(s.w[i * NB:j * NB]); return (s12(x) + 1j * s12(x >> 12)).astype(np.complex64)
    def span(s, a, b): return np.searchsorted(s.t, [a, b])
    def power(s, i, j, step=1):
        """in band (5805 +-1.6 MHz) and strongest line within 60 kHz of it, dBFS, by bank"""
        w = np.hanning(NB); f = np.fft.fftfreq(NB, 1 / FS) - 5.02e6; z = np.stack([s.z(k, k + 1) for k in range(i, j, step)]); p = np.abs(np.fft.fft((z - z.mean(1, keepdims=True)) * w, axis=1)) ** 2 / w.sum() ** 2 / 2048 ** 2
        return db(p[:, np.abs(f) < 1.6e6].sum(1) / 1.5), db(p[:, np.abs(f) < 60e3].max(1))
def phy(a, clr=0, val=0):
    with open(DBG + 'phy', 'w') as f: f.write(f'{a:x} {clr:x} {val:x}')
    return int(open(DBG + 'phy').read().split()[1], 16)
def wave(rate, cal=False):
    """int16 I/Q without the carrier correction. cal: 1 s of tone, a fifth each with 0, +CAL and -CAL in I, +CAL and -CAL in Q added"""
    n = int((1 if cal else .5) * sent(rate)); t = np.arange(n) / sent(rate); tone = .3 * 32767 * np.exp(2e6j * np.pi * t)
    if cal: x = tone + 64 * CAL * np.repeat([0, 1, -1, 1j, -1j], n // 5)
    else:
        w = B.wave(512 if LONG else int(1.5 * base(rate) / 2 / B.N))
        if rate in BASE:
            from fractions import Fraction; from scipy.signal import resample_poly
            u = Fraction(7.5e6 / BASE[rate]).limit_denominator(100); w = resample_poly(w, u.numerator, u.denominator, window=('kaiser', 9.0))
        if LONG: w = np.tile(w, int(7.4 * sent(rate) / len(w)))
        x = np.concatenate([tone, w * 63.99])
    return np.round(np.stack([x.real, x.imag * (16384 / 15729 if cal else 1)], 1)).astype('<i2')
def offset(x, null): return np.clip(x + np.round(64 * np.array([null[0], null[1] * 16384 / 15729])).astype(int), -32768, 32767).astype('<i2').tobytes()
def leak(r, t0, t1):
    """from the recording of a calibration: what is left of the carrier (I, Q), DAC steps, and how well the five powers fit"""
    i, j = r.span(t0, t1); a, _ = r.power(i, j, 1); on = np.flatnonzero(a > -45)
    if len(on) < .9 * FS / NB: raise RuntimeError('calibration not received')
    P = []; bank = .2 * FS / NB
    for k in range(5):
        a = i + on[0] + int((k + .2) * bank); q = []
        for m in range(3):
            z = np.concatenate([r.z(b, b + 1) for b in range(a + m * 90, a + m * 90 + 64)]); n = len(z); F = np.fft.fft(z * np.hanning(n)); f = np.fft.fftfreq(n, 1 / FS); T = np.abs(f - 6e6) < 150e3; p = np.flatnonzero(T)[np.abs(F[T]).argmax()]
            q.append((np.abs(F[np.abs(f - f[p] + 1e6) < 300]).max() / np.abs(F[p])) ** 2)
        P.append(np.median(q))
    g = (P[1] + P[2] + P[3] + P[4] - 4 * P[0]) / 4 / CAL ** 2; c = (P[1] - P[2]) / 4 / CAL / g, (P[3] - P[4]) / 4 / CAL / g      # power = g |c + offset|^2
    return c, float(np.sqrt(P[0] / g)), db(np.array(P)).round(1).tolist()
def send():
    TOOLS, RXT, UB, OUT = sys.argv[3:7]; T = load('sdr_tx', TOOLS + '/sdr_tx.py'); dry = os.environ.get('DRY') == '1'; R = []; rc = 1; P = []; UB = UB.split(',')
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry: sys.exit('SDR_TX is not as it should be')
    say = lambda *a: print(time.strftime('%T'), *a, flush=True); X = {(n == 'calibration', r): wave(r, n == 'calibration') for n, _, r in RUNS}; null = NULL; assert all(abs(x.astype(int)).max() < .75 * 32768 for x in X.values())
    open(DBG + 'tx_dry', 'w').write('Y' if dry else 'N'); os.makedirs(OUT); up = set()
    for k in ('pace', 'chunk'):
        if os.environ.get(k.upper()): open(DBG + 'dplay_' + k, 'w').write(os.environ[k.upper()])
    say('dry' if dry else 'ON AIR', 'pace', open(DBG + 'dplay_pace').read().strip(), 'words a message', open(DBG + 'dplay_chunk').read().strip())
    def follow(b, p):
        with open(f'{OUT}/rx{b}.log', 'w') as f:
            for l in p.stdout:
                f.write(l); f.flush()
                if '"streaming"' in l: up.add(b)
    try:
        if phy(BUS) >> 2 & 63 != 4: raise RuntimeError('bus divider')
        for b in UB:
            p = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', b, '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', os.environ.get('RXGAIN', '0'), '--seconds', '70' if LONG else '40', '--rec', f'{OUT}/rx{b}', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            P.append(p); threading.Thread(target=follow, args=(b, p), daemon=True).start()
        t = time.time()
        while len(up) < len(UB):
            if time.time() > t + 12 or any(p.poll() is not None for p in P): raise RuntimeError(f'receivers: only {up}')
            time.sleep(.02)
        def level():
            t = time.time(); r = Rec(OUT, UB[0])
            while (not len(r.t) or r.t[-1] < t + .4) and time.time() < t + 4: time.sleep(.05); r = Rec(OUT, UB[0])
            if r.t[-1] < t + .4: raise RuntimeError('the recording stands still')
            i, j = r.span(t, t + .4); a, l = r.power(i, j, max(1, (j - i) // 150)); return float(np.median(a)), float(np.median(l))
        os.sched_setaffinity(0, T.quiet_cpus()); quiet = min((level() for _ in range(2)), key=lambda l: l[1]); say(f'before: {quiet[0]:.1f} dBFS, strongest line {quiet[1]:.1f}; CPUs {sorted(os.sched_getaffinity(0))}')
        if quiet[0] > -60: raise RuntimeError('somebody else is on 5805 MHz: nothing sent')      # (2026-12-25: an analogue video transmitter, -40)
        for name, d, rate in RUNS:
            cal = name == 'calibration'; x = offset(X[cal, rate], null); n = len(x) // 4; say('sending', name); phy(BUS, 0xfc, d << 2)
            if phy(BUS) >> 2 & 63 != d or open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('divider or tx_dry not as it should be')
            t0 = time.time(); r = T.stream((x[k:k + 262144] for k in range(0, len(x), 262144)), sent(rate)); t1 = time.time(); phy(BUS, 0xfc, 4 << 2); R.append(dict(name=name, rate=rate, d=d, t0=t0, t1=t1, res=r)); time.sleep(.3)
            for _ in range(3):                                  # (others may send there for a moment)
                l = level()
                if l[1] < quiet[1] + 6: break
            say(f'{name}: {r}; afterwards {l[0]:.1f} dBFS, strongest line {l[1]:.1f}')
            if LONG and not cal: time.sleep(2.5)
            if cal and not dry:
                c, rest, p = leak(Rec(OUT, UB[0]), t0, t1); say(f'carrier left: I {c[0]:+.1f}, Q {c[1]:+.1f} DAC steps ({rest:.1f} by the power without an offset); powers {p}')
                if max(map(abs, c)) > 40 or abs(rest - np.hypot(*c)) > 2: raise RuntimeError('the calibration makes no sense')
                null = null[0] - c[0], null[1] - c[1]; say(f'correction now {null[0]:+.1f}, {null[1]:+.1f}')
            if l[1] >= quiet[1] + 6: raise RuntimeError('5805 MHz not quiet')
            if r['samples'] != n or r['end'] != 1 or r['errno'] or r['cuts'] or r['gaps']: raise RuntimeError('not as it should be')
        rc = 0
    except Exception as e: say('STOPPED:', repr(e))
    finally:
        phy(BUS, 0xfc, 4 << 2)
        for p in P:
            if p.poll() is None: p.send_signal(signal.SIGINT)
        for p in P: p.wait(10)
        json.dump(R, open(OUT + '/runs.json', 'w'))
    sys.exit(rc)
def quality(z, rate, name, piece=.2):
    """z: samples, or (Rec, first bank, last bank), taken PIECE seconds at a time with a frame of overlap: the whole burst at once needs over 5 GB"""
    F = []; f = 5e6; rate0 = base(rate); ov = 2.3 * 2 * B.N / rate0; slots = 0
    if isinstance(z, tuple):
        r, i, j = z; st = int(piece * FS / NB); slots = int((j - i) * NB / FS * rate0 / 2 / B.N)
        for k in range(i, j - int(ov * FS / NB), st): y = r.z(k, min(j, k + st + int(np.ceil(ov * FS / NB)))); G, _, f = B.rx(y - y.mean(), FS, 5e6, rate); F += G
    else: F, slots, f = B.rx(z - z.mean(), FS, 5e6, rate)
    if len(F) < 3: print(f'  {len(F)} frames of {slots}: no usable signal'); return
    B.report('  ' + name, F, slots, f - 5e6, rate0); F = list({x['n']: x for x in F}.values()); E = np.stack([np.abs(x['err']) ** 2 for x in F]); n = np.array([x['n'] for x in F])
    sps = 2 * sent(rate) / base(rate); pos = ((int(.5 * sent(rate)) + n[:, None] * sps * B.N + sps * np.arange(B.N)) % 4096).astype(int) // 32; e = np.bincount(pos[:, B.DATA].ravel(), E[:, B.DATA].ravel(), 128) / np.bincount(pos[:, B.DATA].ravel(), minlength=128); m = np.median(e); hot = np.flatnonzero(e > 2 * m)
    print(f'     over the card\'s 4096-sample block: SNR {-db(m):.1f} dB typical, worst 32 samples {-db(e.max()):.1f} dB; {len(hot) * 32} samples 3 dB worse, {100 * (e[hot] - m).sum() / e.sum():.0f} % of all error power', flush=True)
def one(OUT, b):
    print(f'=== receiver on bus {b}')
    r = Rec(OUT, b); gaps = np.flatnonzero(np.diff(r.ix['seq'][:r.n].astype(np.int64)) != 1)
    for x in json.load(open(OUT + '/runs.json'))[slice(*(int(os.environ['RUN']) + k for k in (0, 1))) if 'RUN' in os.environ else slice(None)]:
        if x['name'] == 'calibration': continue
        i, j = r.span(x['t0'], min(x['t1'], x['t0'] + 3)); a, _ = r.power(i, j, 2); fl = np.median(r.power(*r.span(x['t0'] - .5, x['t0'] - .1))[0]); on = np.flatnonzero(a > fl + 10) * 2
        if len(on) < 100: print(x['name'], 'nothing received'); continue
        sys.stdout.flush(); i0, i1 = i + on[0], min(i + on[-1], i + on[0] + int(2.6 * FS / NB)) if LONG else i + on[-1]; k0, k1 = i0 + int(.1 * FS / NB), i0 + int(.4 * FS / NB); w = np.hanning(NB); f = np.fft.fftfreq(NB, 1 / FS); P = np.median(np.abs(np.fft.fft(np.stack([r.z(k, k + 1) for k in range(k0, k1, 4)]) * w, axis=1)) ** 2, 0) / w.sum() ** 2 / 2048 ** 2
        m = np.abs(f - 6e6) < 150e3; ft = f[m][P[m].argmax()]; pk = lambda c: float(db(P[np.abs(f - c) < 40e3].max())); fs = 32768e6 / round(32768e6 / sent(x['rate'])); l = pk(ft)
        print(f"{x['name']}: on for {(i1 - i0) * NB / FS:.2f} s, tone {l:.1f} dBFS, floor there {fl:.1f}; to the tone: carrier {pk(ft - 1e6) - l:.1f}, image {pk(ft - 2e6) - l:.1f}, copy at {(ft - fs) / 1e6 - 5:+.1f} MHz {pk(ft - fs) - l:.1f} dB; late {x['res']['late']} of {x['res']['samples']}, ring low {x['res']['ring_low']}; receiver gaps {int(((gaps >= i0) & (gaps < i1)).sum())}")
        quality((r, i0 + int(.56 * FS / NB), i1 - int(.03 * FS / NB)), x['rate'], x['name'])
def ev():
    for b in sorted(f[2:-6] for f in os.listdir(sys.argv[3]) if f.endswith('.banks')): one(sys.argv[3], b)
def sim():
    for rate in (5e6, 6.5e6, 7.5e6):
        x = B.wave(int(.3 * rate / 2 / B.N))
        for late in (0, 1):
            y = x.copy()
            if late: k = np.arange(len(y)) % 4096 < 22; y[k] = np.roll(y, 1)[k]      # every block's first 22 samples one late
            quality(B.simz(y, rate, FS, 25), rate, f'sim {rate / 1e6} MS/s, 25 dB' + (', 22 samples in 4096 one late' if late else ''))
dict(send=send, eval=ev, sim=sim)[sys.argv[1]]()
