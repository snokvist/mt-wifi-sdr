# (37/32: the card plays periods of whole 1/256 cycles, and 5.78125 MS/s is one within 4 ppm; 7/6 was 66 ppm off and spoiled every long packet.)
# The MT7921 at several strengths: 3 modulations taking turns, SECS each at 5745 MHz. TRANSMITS unless tx_dry; needs the owner's OK each time. Its own 8812BU records at gain 0: level, beside the band, quiet after.
#   python3 -I far7.py TOOLS RXT BUS OUT SECS KHZ dry|air STEP ...      stops at the first step that isn't as expected
import fcntl, json, os, re, struct, shutil, signal, subprocess, sys, tempfile, time
H = os.path.dirname(os.path.abspath(__file__)); TOOLS, RXT, BUS, OUT, SECS, KHZ, MODE = sys.argv[1:8]; STEPS = sys.argv[8:]          # STRENGTH[:UP/DN[:CHUNK[:n|0[:SECONDS[:LO_KHZ]]]]]   n: with null22.py's correction, 0: without
SECS = float(SECS); DRY = MODE == 'dry'; sys.path[:0] = [H, TOOLS]; import numpy as np, sdr_tx as T, tx_null as N, mix7
exec('UP, DN, FS = 37, 32, 5e6\n' + re.search(r'def shape\(x\):.*?tobytes\(\)\n', open(H + '/far5.py').read(), re.S)[0]); RATE = int(FS * UP / DN); G = '/sys/kernel/debug/mt7921_sdr/tx_dry'; P = '/sys/module/mt7921e/parameters/'; say = lambda *a: print(*a, flush=True); db = N.db
if (open(P + 'sdr_tx').read().strip() == 'N') != DRY: sys.exit('SDR mode is not as it should be')
if DRY: open(G, 'w').write('Y')
elif open(G).read().strip() != 'N': sys.exit('tx_dry')
NULL = [0, 0]
if os.path.exists(OUT + '/null.json'): NULL = json.load(open(OUT + '/null.json')).get('null') or [0, 0]
res = []; ref = None; rx = None; d = None; signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped'))
def end_rx():
    if rx and rx.poll() is None:
        rx.send_signal(signal.SIGINT)
        try: rx.wait(6)
        except subprocess.TimeoutExpired: rx.kill(); rx.wait()
    if d: shutil.rmtree(d, ignore_errors=True)
def bands(z):
    """by 0.1 ms: power within 5 MHz round the carrier, and 5.5 to 9.5 MHz below it"""
    n = 2000; z = z[:len(z) // n * n].reshape(-1, n); w = np.hanning(n).astype(np.float32); F = abs(np.fft.fft(z * w, axis=1)) ** 2 / (n * (w ** 2).sum()); f = np.fft.fftfreq(n, 1 / N.FS) - N.OFF; return F[:, abs(f) < 2.3e6].sum(1), F[:, (f < -5.5e6) & (f > -9.5e6)].sum(1)
if ':many:' in STEPS[0]: exec(open(H + '/many.py').read()); sys.exit(rc)
try:
    for s, what in enumerate(STEPS):
        w_ = what.split(':'); secs = float(w_[4]) if len(w_) > 4 else SECS; lo = float(w_[5]) if len(w_) > 5 else 0.; power = int(w_[0]); UP, DN = map(int, (w_[1] if len(w_) > 1 else '16/15').split('/')); RATE = int(FS * UP / DN)
        if os.path.exists(G.replace('tx_dry', 'dplay_chunk')): open(G.replace('tx_dry', 'dplay_chunk'), 'w').write(w_[2] if len(w_) > 2 else '8')
        nul = NULL if len(w_) < 4 or w_[3] == 'n' else [0, 0]; fd = os.open('/dev/mt7921_sdr', os.O_RDWR)
        try: fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', 5745000000)); fcntl.ioctl(fd, N.TX_NULL, struct.pack('<hh', *(round(64 * v) for v in nul)))
        finally: os.close(fd)
        d = tempfile.mkdtemp(prefix='s7-', dir=OUT); rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', BUS, '--port', '1', '--freq', str(int(5745e6 - N.OFF)), '--rate', '2', '--gain', '0', '--seconds', str(secs + 9), '--rec', d + '/r', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def wait(t):
            e = time.time() + 9
            while time.time() < e and rx.poll() is None:
                try:
                    r = N.Recording(d + '/r')
                    if r.n and r.t[-1] > t: return r
                except (OSError, ValueError): pass
                time.sleep(.05)
            raise RuntimeError('the receiver does not run')
        wait(time.time()); t = time.time(); r = wait(t + .55); i, j = np.searchsorted(r.t, [t, t + .5]); l0 = N.line(r, i, j)
        if why := N.busy(r, i, j): raise RuntimeError(f'the channel is not free: {why}')
        src = mix7.paced(shape, s, float(KHZ) - lo, secs); t0 = time.time(); q = T.stream(src, RATE, power, mhz=5745 + lo / 1e3); t1 = time.time()
        r = wait(t1 + .55)
        for q_, at in enumerate((t0 + .05, (t0 + t1) / 2, t1 - .35)):          # raw, 20 MS/s, the carrier at +5 MHz: 0.1 s from the start, the middle and the end
            i = int(np.searchsorted(r.t, at)); np.save(f'{OUT}/raw-{s}-{q_}.npy', r.z(i, min(i + int(.1 * N.FS / N.NB), r.n - 1)).ravel())
        i, j = np.searchsorted(r.t, [t1 - 1.2, t1 - .4]); b, o = bands(r.z(i, j).ravel()); lo = np.percentile(b, 20); on = b > 4 * lo if not DRY else b < 0
        i, j = np.searchsorted(r.t, [t1 + .1, t1 + .5]); l1 = N.line(r, i, j); why = N.busy(r, i, j); a = dict(what=what, null=nul, power=power, res=q, before=float(l0), after=float(l1), idle=float(db(lo)), level=float(db(np.median(b[on]))) if on.any() else None, beside=float(db(np.median(o[on]))) if on.any() else None, beside_idle=float(db(np.median(o[~on]))), t=[t0, t1]); res.append(a)
        end_rx(); say(json.dumps(a))
        if q['end'] != 1 or q['errno'] or q['cuts'] or q['late']: raise RuntimeError('not sent as it should be')
        if why or l1 > l0 + 6: raise RuntimeError(f'is the transmitter off? {why} {l1 - l0:.0f} dB')
        if not DRY:
            if a['level'] is None and a['idle'] > -60: a['level'] = float(db(np.percentile(b, 95)))          # the carrier hides the packets: heard all the same
            if a['level'] is None: raise RuntimeError('not heard')
            ref = a['level'] - power * .1188 if ref is None else ref
            if abs(a['level'] - power * .1188 - ref) > 6: raise RuntimeError(f'the level is {a["level"] - power * .1188 - ref:+.1f} dB from what this step should give')
    say('all steps done'); rc = 0
except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e: say('far7.py:', repr(e)); rc = 1
finally:
    end_rx()
    json.dump(res, open(OUT + '/far7.json', 'w'))
sys.exit(rc)
