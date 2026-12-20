# mt-wifi-sdr evidence: ../2026-12-20-tx-channels/chair.py for 5825 MHz only, as a stream, 4 x 1.5 s: port 1 0xc04 [20:0] new (5825's own), old (5805's), old, new.
#   sudo DRY=1 python3 -I tx5825.py send RXTEST OUTDIR DATA5.cs16 TOOLS_DIR     nothing on air: SDR mode up WITHOUT SDR_TX, tx_dry=Y
#   sudo python3 -I tx5825.py send ...                                           TRANSMITS 4 x 1.5 s once. Needs the owner's OK each time.
#   python3 -I tx5825.py eval OUTDIR
import importlib.util, json, os, signal, subprocess, sys, threading, time
import numpy as np
E = os.path.dirname(os.path.abspath(__file__)) + '/../'
def load(p):
    s = importlib.util.spec_from_file_location('m', p); m = importlib.util.module_from_spec(s); a, sys.argv = sys.argv, ['x']
    try: s.loader.exec_module(m)
    except (SystemExit, IndexError): pass
    sys.argv = a; return m
A = load(E + '2026-12-19-tx-stream/txair.py'); B = load(E + '2026-12-18-tx/bench.py'); RUNS = [(5825, 1)] * 4; KIND = ['new', 'old', 'old', 'new']; RATE, NT, NF = 5e6, 3500000, 650; DBG = '/sys/kernel/debug/mt7921_sdr/'
def signal_(data):
    t = np.arange(NT) / RATE; x = np.empty(2 * NT); x[0::2] = .3 * 32767 * np.cos(2e6 * np.pi * t); x[1::2] = .3 * 32767 * np.sin(2e6 * np.pi * t); d = np.fromfile(data, '<i2', 2 * NF * 10000); assert len(d) == 2 * NF * 10000 and abs(d.astype(int)).max() < .751 * 32768
    return np.round(x).astype('<i2').tobytes() + d.tobytes()
def phy(a, clr=0, val=0):
    with open(DBG + 'phy', 'w') as f: f.write(f'{a:x} {clr:x} {val:x}')
    return int(open(DBG + 'phy').read().split()[1], 16)
def steady(r, a, b, n=150):
    """dBFS around the channel (+-1.6 MHz) and of the strongest line within 60 kHz of it, medians over time: what is always there, not the rare strong pulses of others"""
    i, j = r.span(a, b); w = np.hanning(A.NB); f = np.fft.fftfreq(A.NB, 1 / A.FS) - 5.02e6; z = np.stack([r.z(k, k + 1) for k in np.linspace(i, j - 1, min(n, j - i)).astype(int)]); p = np.abs(np.fft.fft((z - z.mean(1, keepdims=True)) * w, axis=1)) ** 2 / w.sum() ** 2 / 2048 ** 2
    return float(db(np.median(p[:, np.abs(f) < 1.6e6].sum(1)) / 1.5)), float(db(np.median(p[:, np.abs(f) < 60e3].max(1)) / np.median(p[:, (np.abs(f) > 1e5) & (np.abs(f) < 5e5)])))
def send():
    RXT, OUT, DATA, TOOLS = sys.argv[2:6]; T = load(TOOLS + '/sdr_tx.py'); T.fcntl = Shim(T); dry = os.environ.get('DRY') == '1'; x = signal_(DATA); assert len(x) // 4 == 10000000 and len(RUNS) == 4
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry: sys.exit('SDR_TX is not as it should be')
    if dry: open(DBG + 'tx_dry', 'w').write('Y')
    say = lambda *a: print(time.strftime('%T'), *a, flush=True); P = []; R = []; rc = 1
    try:
        for ch in dict.fromkeys(c for c, _ in RUNS):
            O = f'{OUT}/{ch}'; os.makedirs(O); P = []; up = set()
            def follow(n, p):
                for l in p.stdout:
                    if '"streaming"' in l: up.add(n)
            for n, ex in (('bus8', ['--bus', '8', '--rate', '2']), ('bus1', ['--bus', '2', '--rate', '1', '--gapped'])):
                p = subprocess.Popen([RXT, '--pid', '0xb812', *ex, '--port', '1', '--freq', str((ch - 5) * 1000000), '--gain', '0', '--seconds', '45', '--rec', f'{O}/{n}', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); P.append(p); threading.Thread(target=follow, args=(n, p), daemon=True).start()
            t = time.time()
            while len(up) < 2:
                if time.time() > t + 10 or any(p.poll() is not None for p in P): raise RuntimeError(f'{ch}: receivers: only {up}')
                time.sleep(.02)
            def level():
                t = time.time(); r = A.Rec(O); e = t + 4
                while (not len(r.t) or r.t[-1] < t + .5) and time.time() < e: time.sleep(.05); r = A.Rec(O)
                if r.t[-1] < t + .5: raise RuntimeError(f'{ch}: recording stands still')
                return steady(r, t, t + .5)
            os.sched_setaffinity(0, T.quiet_cpus()); say('sender on CPUs', sorted(os.sched_getaffinity(0)))
            base = min((level() for _ in range(2)), key=lambda l: l[1])
            for c, on in RUNS:
                if c != ch: continue
                phy(0x8300d034, 0x07ff07ff, 0x80 if on else 0); phy(0x8300d044, 0x7ff, 0x100 if on else 0x200); f = phy(0x8300d034), phy(0x8300d044)
                if f != ((0x80, 0x100) if on else (0, 0x200)) or open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('filter or tx_dry not as it should be')
                t0 = time.time(); T.fcntl.kind = KIND[len(R)]; r = T.stream((x[k:min(k + 524288, 30000000)] for k in range(0, 30000000, 524288)), RATE, mhz=ch); t1 = time.time(); c04 = rf(0xc04); say(KIND[len(R)], f'c04 {c04:08x}'); still = (phy(0x8300d034), phy(0x8300d044)) == f; R.append(dict(ch=ch, filter=on, t0=t0, t1=t1, res=r, taps_still_set=still, kind=KIND[len(R)], c04=c04)); time.sleep(.3)
                for k in range(3):                              # (others may send there for a moment)
                    l = level()
                    if l[1] < base[1] + 6: break
                say(f'{ch} MHz, filter {"on" if on else "off"}: {r}; filter registers unchanged: {still}; afterwards {l[0]:.1f} dBFS, strongest line {l[1]:.1f} (before: {base[0]:.1f}, {base[1]:.1f})')
                if c04 != (1769 << 21 | (0x3ff0 if R[-1]['kind'] == 'new' else 0x3450)) or r['samples'] != 7500000 or r['end'] != 1 or r['errno'] or r['gaps'] or r['cuts']: raise RuntimeError('not as it should be')
                if l[1] >= base[1] + 6: raise RuntimeError(f'{ch} MHz not quiet')
            for p in P: p.send_signal(signal.SIGINT)
            for p in P: p.wait(10)
        rc = 0
    except Exception as e: say('STOPPED:', repr(e))
    finally:
        phy(0x8300d034, 0x07ff07ff, 0x80); phy(0x8300d044, 0x7ff, 0x100)
        for p in P:
            if p.poll() is None: p.terminate()
        json.dump(R, open(OUT + '/runs.json', 'w'))
    sys.exit(rc)
db = lambda p: 10 * np.log10(np.maximum(p, 1e-15))
def spectrum(z, fs):                                            # z: rows of contiguous samples
    w = np.hanning(z.shape[1]); return np.fft.fftfreq(z.shape[1], 1 / fs), np.median(np.abs(np.fft.fft(z * w, axis=1)) ** 2, 0) / w.sum() ** 2
def tone(z8, z1, ch):
    """z8 (20 MS/s), z1 (40): rows of samples with the tone; the channel is at +5 MHz"""
    f, p = spectrum(z8, 20e6); pk = lambda f, p, x, w=40e3: p[np.abs(f - x) < w].max(); m = np.abs(f - 6e6) < 150e3; ft = f[m][p[m].argmax()]; l = pk(f, p, ft, 8e3); c = ft - 1e6
    g, q = spectrum(z1, 40e6); m = np.abs(g - ft) < 60e3; gt = g[m][q[m].argmax()]; lq = pk(g, q, gt, 15e3); fs = 32768e6 / 6554; cp = {f'{1 + k * 5:+d}': round(float(db(pk(g, q, gt + k * fs) / lq)), 1) for k in (-1, 1, -2, -3, -4, -5)}
    near = np.abs(f - c) < 2.4e6; away = near & (np.abs(f - ft) > 60e3) & (np.abs(f - c) > 30e3) & (np.abs(f - 2 * c + ft) > 30e3)
    return dict(offset_khz=round((c - 5e6) / 1e3, 1), ppm=round((c - 5e6) / ch, 2), level=round(float(db(l / 2048 ** 2)), 1), carrier=round(float(db(pk(f, p, c) / l)), 1), image=round(float(db(pk(f, p, 2 * c - ft) / l)), 1), other_line=round(float(db(p[away].max() / l)), 1), copies=cp)
def quality(z, rf=5805e6):
    """z: 20 MS/s with bench frames"""
    F, slots, f = B.rx(z - z.mean(), 20e6, 5e6, RATE, rf=rf); e = np.concatenate([np.abs(x['err'][B.DATA]) ** 2 for x in F]) if F else np.ones(1)
    return dict(frames=len(F), slots=slots, snr=round(float(-db(e.mean())), 1), qpsk_errors=int(sum(x['bad'][B.POS[0]].sum() for x in F)), qam16_errors=int(sum(x['bad'][B.POS[1]].sum() for x in F)))
class Shim:
    """fcntl for sdr_tx.py: before TX_START port 1 0xc04 gets the new or the old [20:0], and the synthesizer loads again, for both alike"""
    def __init__(s, T): s.T = T; s.kind = None
    def ioctl(s, fd, req, *a):
        import fcntl
        if req == s.T.TX_START:
            rf(0xc04, 1769 << 21 | (0x3ff0 if s.kind == 'new' else 0x3450)); rf(0xc68, 0x80000000 | rf(0xc28) & 0x3fffffff); time.sleep(.005)
        return fcntl.ioctl(fd, req, *a)
def rf(a, v=None):
    with open(DBG + 'rf', 'w') as f: f.write(f'1 {a:x}' + ('' if v is None else f' {v:x}'))
    return int(open(DBG + 'rf').read().split()[1], 16)
class Any:
    def __init__(s, pre): s.ix = np.fromfile(pre + '.banks', A.DT); s.w = np.memmap(pre + '.u64', '<u8', mode='r'); s.n = min(len(s.ix), len(s.w) // A.NB); s.t = s.ix['t'][:s.n]
    def rows(s, a, b, n=150): i, j = np.searchsorted(s.t, [a, b]); return np.stack([A.Rec.z(s, k, k + 1) for k in np.linspace(i, j - 1, n).astype(int)]) if j - i > 5 else None
def ev():
    for x in json.load(open(sys.argv[2] + '/runs.json')):
        O = f"{sys.argv[2]}/{x['ch']}"; r8, r1 = Any(O + '/bus8'), Any(O + '/bus1'); on = x['t1'] - 1.51; z8, z1 = r8.rows(on + .15, on + .6), r1.rows(on + .15, on + .6); i, j = np.searchsorted(r8.t, [on + .85, on + 1.4]); d = np.diff(r8.ix['seq'][i:j].astype(np.int64)); z = A.Rec.z(r8, i, min(j, i + 1200))
        print(x['kind'], f"{x['ch']} MHz, filter {'on ' if x['filter'] else 'off'}: {tone(z8, z1, x['ch'])}; {quality(z)}; breaks {int((d != 1).sum())}", flush=True)
def sim():
    rng = np.random.default_rng(1); r = 32768e6 / 6554; X = B.wave(40) / 512; n = 8192 * 100
    def rx(x, fs, f0): t = np.arange(n) / fs; i = (t * r).astype(int) % len(x); return x[i] * np.exp(2j * np.pi * f0 * t) * 1000 + rng.normal(0, 4, n) + 1j * rng.normal(0, 4, n)
    k = np.arange(len(X)); t = np.exp(2j * np.pi * k * round(len(X) / 5) / len(X)); t = t + .03 * t.conj() + .01; print(tone(rx(t, 20e6, 5.02e6).reshape(100, -1), rx(t, 40e6, 5.02e6).reshape(100, -1), 5805), '(expected: +20 kHz, carrier -40, image -30.5, copies by sinc -12, -15.6, -19, -23, -25.6, -27.6)'); print(quality(rx(X, 20e6, 5.02e6)))
dict(send=send, eval=ev, sim=sim)[sys.argv[1]]()
