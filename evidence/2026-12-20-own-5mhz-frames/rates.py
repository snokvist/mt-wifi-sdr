# mt-wifi-sdr evidence, rates.py prep|air OUT : 5 MHz wide Wi-Fi frames of the MT7922 at a choice of rates, 5805 MHz (session.sh loads the test driver first; run as root).
# prep: both registers on and off, also by channel change and interface down, NO frame injected. air: TRANSMITS about 2 s: one frame, then 3 series, each only if the last was at its rate and the air is quiet again. Owner's OK each time.
import json, os, glob, socket, struct, subprocess, sys, threading, time, numpy as np
MODE, OUT = sys.argv[1:3]; IF = 'wlp2s0'; FS, FC, F0 = 40e6, 5795e6, 5805e6
D = (glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76/nb5') or [''])[0]
t00 = time.time(); say = lambda *a: print(time.strftime('%T'), *a, flush=True)
def nb5(v=None):
    if v is not None: open(D, 'w').write(str(v))
    a, t, m = open(D).read().split(); return int(a), int(t, 16), int(m, 16)
P = []; ready = {}
def follow(n, p, word, f):
    for l in p.stdout:
        f.write(l); f.flush()
        if word in l: ready.setdefault(n, time.time())
def start(n, cmd, word, name, **k):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **k); P.append(p); threading.Thread(target=follow, args=(n, p, word, open(f'{OUT}/{name}', 'w')), daemon=True).start()
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from rec import Rec, psd, band
def level(a, b):
    r = Rec(OUT); q, n = psd(r, a, b); return band(q, F0 - FC, 2.5e6), n                              # dBFS in our 5 MHz
def wait_rows(t):
    e = time.time() + 5
    while time.time() < e:
        r = Rec(OUT)
        if r.n and r.t[-1] >= t: return
        time.sleep(.05)
    raise RuntimeError('the recording stands still')
def quiet(what, base=None, secs=.8):
    t = time.time() + .1; time.sleep(secs + .1); wait_rows(t + secs); l, n = level(t, t + secs); ok = base is None or l < base + 4
    say(f'{"quiet" if ok else "NOT QUIET"} {what}: {l:.1f} dBFS in 5802.5-5807.5 MHz ({n} banks)')
    if not ok: raise RuntimeError('not quiet')
    return l
SA = bytes.fromhex('025605050505')
SERIES = [('OFDM', 12), ('OFDM', 24), ('OFDM', 48)]; SIZES = (202, 1006)                  # (16 + 8 size) is a whole number of symbols at all three rates: the card cuts the last one          # HT: MCS; OFDM: 500 kb/s units at 20 MHz timing. Fourth run: OFDM 72, 96, 108, sizes 214 and 1078
BITS = {('HT', m): b for m, b in enumerate((26, 52, 78, 104))} | {('OFDM', r): 2 * r for r in (12, 24, 48, 72, 96, 108)}       # data bits a symbol
CHIP = {('HT', m): 12 + m for m in range(4)} | {('OFDM', 12): 4, ('OFDM', 24): 6, ('OFDM', 48): 8, ('OFDM', 72): 9, ('OFDM', 96): 10, ('OFDM', 108): 11}              # the 8812BU's rate number
def frame(k, kind, size):
    if kind[0] == 'HT': rt = struct.pack('<BBHIHBBB', 0, 0, 13, 1 << 15 | 1 << 19, 8, 7, 0, kind[1])              # no ACK; MCS, 20 MHz, long guard interval
    else: rt = struct.pack('<BBHIBxH', 0, 0, 12, 1 << 2 | 1 << 15, kind[1], 8)
    b = struct.pack('<HH', 8, 0) + b'\xff' * 6 + SA + SA + struct.pack('<H', (k & 0xfff) << 4) + bytes.fromhex('aaaa0300000088b5') + struct.pack('<I', k)
    return rt + b + np.random.default_rng(k).bytes(size - 4 - len(b))                                # size with the checksum
air = lambda kind, size: 4 * ((36e-6 if kind[0] == 'HT' else 20e-6) + 4e-6 * np.ceil((16 + 8 * size + 6) / BITS[kind]))      # s on the air at 5 MHz
def heard():
    """number -> rate of the frames the 8812BU got"""
    G = {}
    for l in open(OUT + '/chip.jsonl'):
        if l.startswith('{"ev":"rx.frame"') and l.endswith('}\n'):
            e = json.loads(l); b = bytes.fromhex(e.get('body', ''))
            if not e['crc'] and len(b) >= 12: G[struct.unpack('<I', b[8:12])[0]] = e['rate']
    return G
rc, log = 1, dict(mode=MODE, marks=[])
mark = lambda w: log['marks'].append((w, time.time()))
try:
    start('rec', [os.environ['RXTEST'], '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', str(int(FC)), '--rate', '1', '--gain', '0', '--seconds', '5' if MODE == 'listen' else '40', '--rec', OUT + '/bus8', '--rec-format', 'u64'], '"streaming"', 'rec.log')
    if MODE == 'air':
        env = dict(os.environ, DEVOURER_PID='0xb812', DEVOURER_USB_BUS='1', DEVOURER_USB_PORT='1', DEVOURER_CHANNEL='161', DEVOURER_NB_BW='5', DEVOURER_STREAM_OUT='1', DEVOURER_RX_KEEP_CORRUPTED='1', DEVOURER_RX_AGG_SA='02:56:05:05:05:05')
        start('chip', [os.environ['DEVOURER_BUILD'] + '/rxdemo'], 'entering RX loop', 'chip.jsonl', env=env)
    t = time.time()
    while len(ready) < 1 + (MODE == 'air') and time.time() < t + 15 and all(p.poll() is None for p in P): time.sleep(.05)
    if len(ready) < 1 + (MODE == 'air'): raise RuntimeError(f'receivers not ready: {list(ready)}')
    if MODE == 'listen': quiet('now, stock driver'); raise SystemExit(0)
    say('receivers ready; registers (on, tick, mode): %d %08x %08x' % nb5()); base = quiet('before')
    _, T0, M0 = nb5(); mark('on'); s = nb5(1); say('switched on: %d %08x %08x' % s)
    if s[0] != 1: raise RuntimeError('did not take')
    quiet('switched on, nothing sent', base, 1.5)
    if MODE == 'air':
        S = socket.socket(socket.AF_PACKET, socket.SOCK_RAW); S.bind((IF, 0)); S.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
        mark('one'); S.send(frame(0, ('OFDM', 12), 200)); time.sleep(.3); quiet('after one frame', base); wait_rows(time.time()); t1 = log['marks'][-1][1]
        l = max(level(t1 + k * .002, t1 + (k + 1) * .002)[0] for k in range(60)); say(f'that frame: up to {l:.1f} dBFS in 2 ms')
        if l < base + 6: say('the frame was not heard; a few more'); mark('few'); [(S.send(frame(1 + k, ('OFDM', 12), 200)), time.sleep(.02)) for k in range(10)]; quiet('after ten more', base); t1 = log['marks'][-1][1]; l = level(t1, t1 + .25)[0]; say(f'those: {l:.1f} dBFS'); 
        if l < base + 1: raise RuntimeError('nothing on the air')
        k, total = 100, 0
        for kind in SERIES:
            mark(f'{kind[0]} {kind[1]}'); log.setdefault('sent', []).append((k, 60, *kind)); t = time.time(); d = 0; k0 = k
            for i in range(60):
                size = SIZES[i % 2]; S.send(frame(k, kind, size)); k += 1; total += air(kind, size); d += air(kind, size) * 1.6
                time.sleep(max(0, t + d - time.time()))
            time.sleep(.15); G = heard(); g = [G[q] for q in range(k0, k) if q in G]; s = nb5()
            say(f'{kind[0]} {kind[1]}: {len(g)} of 60 heard, rates {sorted(set(g))} (asked for {CHIP[kind]})')
            if s != (1, T0 | 10, M0 | 1 << 30): raise RuntimeError(f'the registers did not stay: {s}')
            quiet(f'after {kind[0]} {kind[1]}', base, .3)
            if any(q != CHIP[kind] for q in g): raise RuntimeError('not the rate asked for')       # (would be longer on the air than planned)
            if not g and kind != SERIES[0]: raise RuntimeError('nothing heard')
        mark('end'); say(f'{k - 100} frames, {total:.2f} s on the air by calculation')
        s = nb5(); say('registers after sending: %d %08x %08x' % s)
    mark('off'); s = nb5(0); say('switched off: %d %08x %08x' % s); quiet('switched off', base)
    if MODE == 'prep':                                                                                   # the ways it has to go off by itself
        def run(*c): subprocess.run(c, check=True, timeout=15)
        for what, do in (('channel change', lambda: (run('iw', 'dev', IF, 'set', 'freq', '5785', 'HT20'), run('iw', 'dev', IF, 'set', 'freq', '5805', 'HT20'))), ('interface down', lambda: run('ip', 'link', 'set', IF, 'down'))):
            if nb5(1)[0] != 1: raise RuntimeError('did not take')
            do(); time.sleep(.3); s = nb5(); say(f'{what}: %d %08x %08x' % s)
            if s != (0, T0, M0): raise RuntimeError('not off by itself')
    rc = 0
except Exception as x: say('STOPPED:', type(x).__name__, x)
finally:
    try:
        if D and nb5()[0]: say('switching off: %d %08x %08x' % nb5(0)); quiet('after switching off', base)
    except Exception as x: say('SWITCHING OFF FAILED:', x)
    json.dump(log, open(OUT + '/log.json', 'w')); time.sleep(.2)
    for p in P: p.terminate()
    for p in P:
        try: p.wait(8)
        except subprocess.TimeoutExpired: p.kill()
sys.exit(rc)
