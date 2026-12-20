# mt-wifi-sdr evidence: does the PHY's width mode or its TX clock divider (0x83081000 [30:29]: /4, /8) change what SDR TX sends, above all the clock of the 17-tap TX filter?
# One +1 MHz tone of 1 s (5 MS/s, gain 0, 5805 MHz) per setting; two RTL8812BUs record as in chair.py. Every setting is read back before and after its tone, and undone at the end.
#   sudo DRY=1 python3 -I width.py send RXTEST OUTDIR TOOLS_DIR     nothing on air: SDR mode up WITHOUT SDR_TX, tx_dry=Y
#   sudo python3 -I width.py send ...                               TRANSMITS 6 x 1 s once. Needs the owner's OK each time.
#   python3 -I width.py eval OUTDIR | expect
import importlib.util, json, os, signal, subprocess, sys, threading, time
import numpy as np
s = importlib.util.spec_from_file_location('m', os.path.dirname(os.path.abspath(__file__)) + '/../2026-12-20-tx-channels/chair.py'); C = importlib.util.module_from_spec(s); a, sys.argv = sys.argv, ['x']
try: s.loader.exec_module(C)
except IndexError: pass
sys.argv = a; A, db, DBG, CH, RATE, N = C.A, C.db, C.DBG, 5805, 5e6, 5000000
MODE, MODE1 = 0x83081000, 0x83091000
SETS = [('normal', {}), ('20 MHz wide', dict(w=0)), ('80 MHz wide', dict(w=2)), ('clock / 4', dict(div=0x40000000)), ('clock / 8', dict(div=0x60000000)), ('normal again', {})]
def rf(port, reg, val=None):
    with open(DBG + 'rf', 'w') as f: f.write(f'{port:x} {reg:x}' + ('' if val is None else f' {val:x}'))
    return int(open(DBG + 'rf').read().split()[-1], 16)
state = lambda: [C.phy(MODE), C.phy(MODE1), rf(0, 0x160), rf(1, 0x160)]
def want(home, w=None, div=0):
    h = list(home)
    if w is not None: h = [h[0] & ~0x0f000000 | w << 24, h[1] & ~0x0f000000 | w << 24, h[2] & 0x3fffffff | w << 30, h[3] & 0x3fffffff | w << 30]
    h[0] |= div; return h
def put(v):
    """only what differs; the divider goes off before anything else changes"""
    n = state()
    if n[0] & 0x60000000 and not v[0] & 0x60000000: C.phy(MODE, 0x60000000, 0); n = state()
    for k, a in enumerate((MODE, MODE1)):
        if n[k] != v[k]: C.phy(a, 0xffffffff, v[k])
    for p in (0, 1):
        if n[2 + p] != v[2 + p]: rf(p, 0x160, v[2 + p])
    return state() == v
def level(O):
    """dBFS over the last 0.5 s: around the channel, its strongest line, the strongest line anywhere within +-9 MHz of the receiver; medians over time"""
    t = time.time(); r = A.Rec(O); e = t + 4
    while (not len(r.t) or r.t[-1] < t + .5) and time.time() < e: time.sleep(.05); r = A.Rec(O)
    if not len(r.t) or r.t[-1] < t + .5: raise RuntimeError('recording stands still')
    i, j = r.span(t, t + .5); w = np.hanning(A.NB); f = np.fft.fftfreq(A.NB, 1 / A.FS); z = np.stack([r.z(k, k + 1) for k in np.linspace(i, j - 1, min(120, j - i)).astype(int)]); p = np.median(np.abs(np.fft.fft((z - z.mean(1, keepdims=True)) * w, axis=1)) ** 2, 0) / w.sum() ** 2 / 2048 ** 2
    return (*C.steady(r, t, t + .5), float(db(p[(np.abs(f) < 9e6) & (np.abs(f) > 50e3)].max())))
def send():
    RXT, OUT, TOOLS = sys.argv[2:5]; T = C.load(TOOLS + '/sdr_tx.py'); dry = os.environ.get('DRY') == '1'
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry: sys.exit('SDR_TX is not as it should be')
    if dry: open(DBG + 'tx_dry', 'w').write('Y')
    def term(*_): raise RuntimeError('terminated')
    signal.signal(signal.SIGTERM, term)
    t = np.arange(N) / RATE; x = np.empty(2 * N); x[0::2] = .3 * 32767 * np.cos(2e6 * np.pi * t); x[1::2] = .3 * 32767 * np.sin(2e6 * np.pi * t); x = np.round(x).astype('<i2').tobytes()
    say = lambda *a: print(time.strftime('%T'), *a, flush=True); P = []; R = []; rc = 1; home = None; O = f'{OUT}/{CH}'; os.makedirs(O); up = set()
    quiet = lambda l: l[1] < base[1] + 6 and l[2] < base[2] + 6
    try:
        fd = os.open('/dev/mt7921_sdr', os.O_RDWR); import fcntl, struct; fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', CH * 1000000)); os.close(fd)     # the band's values first
        home = state(); say('as found:', ' '.join(f'{v:08x}' for v in home))
        if home[0] & 0xe0000000 != 0x80000000: raise RuntimeError('the divider is not off as expected')
        def follow(n, p):
            for l in p.stdout:
                if '"streaming"' in l: up.add(n)
        for n, ex in (('bus8', ['--bus', '8', '--rate', '2']), ('bus1', ['--bus', '1', '--rate', '1', '--gapped'])):
            p = subprocess.Popen([RXT, '--pid', '0xb812', *ex, '--port', '1', '--freq', str((CH - 5) * 1000000), '--gain', '0', '--seconds', '45', '--rec', f'{O}/{n}', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); P.append(p); threading.Thread(target=follow, args=(n, p), daemon=True).start()
        t = time.time()
        while len(up) < 2:
            if time.time() > t + 10 or any(p.poll() is not None for p in P): raise RuntimeError(f'receivers: only {up}')
            time.sleep(.02)
        base = min((level(O) for _ in range(2)), key=lambda l: l[2]); say('before, dBFS:', np.round(base, 1).tolist())
        for name, k in SETS:
            v = want(home, **k)
            if not put(v): raise RuntimeError(f'{name}: not taken: {[f"{q:08x}" for q in state()]}')
            if (C.phy(0x8300d034), C.phy(0x8300d044)) != (0x80, 0x100) or open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('filter or tx_dry not as it should be')
            if dry: l = level(O)
            t0 = time.time(); r = T.burst(x, RATE, mhz=CH); t1 = time.time(); held = state() == v; R.append(dict(name=name, ch=CH, t0=t0, t1=t1, res=r, regs=v, held=held)); time.sleep(.3)
            for _ in range(3):                                   # (others may send there for a moment)
                l = level(O)
                if quiet(l): break
            say(f'{name}: {v[0]:08x} {v[2]:08x}: {r}; settings held: {held}; afterwards {np.round(l, 1).tolist()}')
            if not quiet(l): put(home); say('NOT QUIET; with the old settings back:', np.round(level(O), 1).tolist()); raise RuntimeError('not quiet')
            if r['played'] != N or r['end'] != 1 or r['errno'] or not held: raise RuntimeError('not as it should be')
        rc = 0
    except Exception as e: say('STOPPED:', repr(e))
    finally:
        if home: ok = put(home); say('settings back:', ok); rc = rc if ok else 1
        for p in P:
            if p.poll() is None: p.send_signal(signal.SIGINT)
        for p in P:
            try: p.wait(10)
            except subprocess.TimeoutExpired: p.kill()
        json.dump(R, open(OUT + '/runs.json', 'w'), default=float)
    sys.exit(rc)
def fir(f, F): return .5 + .5 * np.cos(2 * np.pi * 8 * f / F)
def expect():
    """copies to the tone, dB, if the filter runs at F: sinc and filter"""
    fs = 32768e6 / 6554
    for n, F in (('full clock', 253e6), ('/ 4', 253e6 / 4), ('/ 8', 253e6 / 8)):
        g = lambda f: np.abs(np.sinc(f / fs) * fir(f, F)); print(f'{n}: tone {db(fir(1e6, F) ** 2 / fir(1e6, 253e6) ** 2):+.1f} dB; copies ' + ', '.join(f'{(1e6 + k * fs) / 1e6:+.0f}: {db((g(1e6 + k * fs) / g(1e6)) ** 2):.1f}' for k in (-1, 1, -2, -3, -4, -5)))
def ev():
    expect()
    for x in json.load(open(sys.argv[2] + '/runs.json')):
        O = f"{sys.argv[2]}/{x['ch']}"; r8, r1 = C.Any(O + '/bus8'), C.Any(O + '/bus1'); on = x['t1'] - 1.01; z8, z1 = r8.rows(on + .15, on + .85), r1.rows(on + .15, on + .85); print(f"{x['name']}: {C.tone(z8, z1, x['ch'])}")
        f, p = C.spectrum(z1, 40e6); p = db(p / 2048 ** 2); L = []                             # whatever is there, wherever it is: the strongest lines, MHz from the channel
        for k in np.argsort(-p):
            if abs(f[k]) > 60e3 and all(abs(f[k] - q) > 200e3 for q, _ in L): L.append((f[k], p[k]))
            if len(L) == 9: break
        print('   strongest: ' + ', '.join(f'{(q - 5e6) / 1e6:+.2f}: {v:.0f}' for q, v in L) + ' dBFS')
dict(send=send, eval=ev, expect=expect)[sys.argv[1]]()
