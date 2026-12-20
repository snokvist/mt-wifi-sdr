# mt-wifi-sdr evidence, live.py prep|air OUT : UDP through link.py: MT7922 (5 MHz frames, 5805 MHz, lowest power) -> 8812BU on bus 1. session.sh loads the test driver first; run as root.
# prep: the whole sequence, but no frame is handed to the card. air: TRANSMITS up to 60 s: 2 s trial, then 20 s at 3, 20 s at 6 and 18 s at 1.5 Mb/s on air; with FAST=1 2 s, then 15 s each at 9, 12 and 13.5. Stops if packets stop arriving or arrive wrong. Owner's OK each time.
import glob, json, os, random, socket, struct, subprocess, sys, threading, time, numpy as np
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import link; from rec import Rec, psd, band
MODE, OUT = sys.argv[1:3]; IF = 'wlp2s0'; AIR = MODE == 'air'; D = glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76/nb5')[0]; FAST = os.environ.get('FAST') == '1'
PH = ([(72, 2), (72, 15), (96, 15), (108, 15)] if FAST else [(24, 2), (24, 20), (48, 20), (12, 18)]) if AIR else [(r, 1) for r in ((72, 96, 108) if FAST else (24, 48, 12))]
say = lambda *a: print(time.strftime('%T'), *a, flush=True); P = []; SENT, GOT = {}, {}; end = threading.Event(); rc, log = 1, []
def nb5(v=None):
    if v is not None: open(D, 'w').write(str(v))
    a, t, m = open(D).read().split(); return int(a), int(t, 16), int(m, 16)
def recorder(name):
    o = f'{OUT}/{name}'; os.makedirs(o); p = subprocess.Popen([os.environ['RXTEST'], '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5795000000', '--rate', '1', '--gain', '0', '--seconds', '15', '--rec', o + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); P.append(p)
    for l in p.stdout:
        if '"streaming"' in l: break
    threading.Thread(target=lambda: [0 for _ in p.stdout], daemon=True).start(); return p, o
def level(o, a, b):
    e = time.time() + 5
    while time.time() < e:
        r = Rec(o)
        if r.n and r.t[-1] >= b: return band(psd(r, a, b)[0], 10e6, 2.5e6)
        time.sleep(.05)
    raise RuntimeError('the recording stands still')
def finish(p): p.terminate(); p.wait(8)
load = lambda k, n: struct.pack('<I', k) + bytes(8) + random.Random(k).randbytes(n - 12)
def sink():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22); s.bind(('127.0.0.1', 5311)); s.settimeout(.2)
    while not end.is_set():
        try: d = s.recv(65535)
        except socket.timeout: continue
        t = time.monotonic_ns(); k, t0 = struct.unpack('<IQ', d[:12]); GOT.setdefault(k, []).append((t - t0, len(d), k in SENT and d[12:] == load(k, SENT[k][0])[12:]))
base = None
try:
    p, o = recorder('before'); t = time.time(); base = level(o, t + .1, t + 1.1); finish(p); say(f'quiet before: {base:.1f} dBFS in our 5 MHz')
    sr = {}; x = link.rxdemo('1'); P.append(x); ready = threading.Event()
    def lines():
        with open(OUT + '/chip.log', 'w') as f:
            for l in x.stdout:
                if 'entering RX loop' in l: ready.set()
                if not l.startswith('{"ev":"rx.frame"'): f.write(l)
                yield l
    threading.Thread(target=link.rx, args=(lines(), 5311, sr), daemon=True).start(); threading.Thread(target=sink, daemon=True).start()
    if not ready.wait(20): raise RuntimeError('receiver not ready')
    _, T0, M0 = nb5(); s = nb5(1); say('switched on: %d %08x %08x' % s); ON = (1, T0 | 10, M0 | 1 << 30)
    if s != ON: raise RuntimeError('did not take')
    out = link.raw(IF) if AIR else (lambda f: None); u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); k = 0; r = random.Random(3)
    for rate, secs in PH:
        stop, st = threading.Event(), {}; w = threading.Thread(target=link.tx, args=(out, rate, 5310, stop, st), daemon=True); w.start(); time.sleep(.15); k0 = k; c0 = sr.get('tail', 0); t = t0 = time.monotonic(); onair = 0
        while t < t0 + secs:
            n = 1400 if r.random() < .5 else r.randrange(60, 400); SENT[k] = (n, rate); d = load(k, n); u.sendto(d[:4] + struct.pack('<Q', time.monotonic_ns()) + d[12:], ('127.0.0.1', 5310)); k += 1; a = link.air(link.frame(0, d, rate)[1], rate); onair += a; t += (a + 450e-6) / .8 * r.uniform(.6, 1.4)      # 80 % of what fits
            new = [GOT[q][0][2] for q in range(max(k0, k - 150), k) if q in GOT]
            if AIR and (time.monotonic() > t0 + 1 and not new or not all(new)): break
            time.sleep(max(0, t - time.monotonic()))
        time.sleep(.3); stop.set(); w.join(); T = time.monotonic() - t0; g = [q for q in range(k0, k) if q in GOT]; s = nb5(); dl = np.array([GOT[q][0][0] for q in g]) / 1e6; wrong = sum(not v[2] for q in g for v in GOT[q]); twice = sum(len(GOT[q]) - 1 for q in g); by = sum(SENT[q][0] for q in g)
        say(f'{rate / 8:g} Mb/s on air, {secs} s: {st.get("sent", 0)} frames given to {"the card" if AIR else "nobody"}, {len(g)} of {k - k0} packets arrived' + (f' ({100 * (1 - len(g) / (k - k0)):.2f} % lost), {wrong} wrong, {sr.get("tail", 0) - c0} with the checksum\'s last bits wrong, {twice} twice, {by * 8 / secs / 1e6:.2f} Mb/s of data; delay ms: median {np.median(dl):.1f}, 99 % {np.percentile(dl, 99):.1f}, worst {dl.max():.1f}' if g else '') + f'; on air {onair if AIR else 0:.1f} s')
        log.append(dict(rate=rate, secs=secs, tail=sr.get('tail', 0) - c0, k0=k0, k1=k, sent=st, got=len(g), wrong=wrong, twice=twice, bytes=by, onair=onair, missing=[q for q in range(k0, k) if q not in GOT][:200]))
        if s != ON: raise RuntimeError(f'the registers did not stay: {s}')
        if AIR and (len(g) < .9 * (k - k0) or wrong): raise RuntimeError('too many packets lost')
        if not AIR and g: raise RuntimeError('something arrived, though nothing was sent')
    rc = 0
except Exception as e: say('STOPPED:', type(e).__name__, e)
finally:
    try:
        if nb5()[0]:
            if base is not None: p, o = recorder('after'); time.sleep(.4)
            t1 = time.time(); s = nb5(0); t2 = time.time(); say('switched off: %d %08x %08x' % s); rc = rc if s[0] == 0 else 1
            if base is not None:
                l = level(o, t2 + .1, t2 + 1.1); q = Rec(o); i, j = np.searchsorted(q.t[:q.n], [t1 - .05, t2 + .3]); pk = max(10 * np.log10((np.abs(q.z(n).reshape(64, -1) - q.z(n).mean()) ** 2).mean(1).max() + 1e-12) for n in range(i, j)); say(f'after the switch-off: {l:.1f} dBFS in our 5 MHz (before: {base:.1f}); loudest 3 us in all 40 MHz around it: {pk:.1f} dBFS'); finish(p); rc = rc if l < base + 4 else 1
    except Exception as e: say('SWITCHING OFF OR CHECKING FAILED:', e); rc = 1
    end.set(); [z.terminate() for z in P if z.poll() is None]
    for z in P:
        try: z.wait(8)
        except subprocess.TimeoutExpired: z.kill()
    json.dump(dict(log=log), open(OUT + '/live.json', 'w'))
sys.exit(rc)
