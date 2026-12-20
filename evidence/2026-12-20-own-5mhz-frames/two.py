# mt-wifi-sdr evidence, two.py prep|air OUT : both directions on one 5 MHz channel (5805 MHz, lowest power). There: MT7922 -> an 8812BU (not the one on bus 8). Back: that same 8812BU (devourer's duplex, 1.5 Mb/s on air) -> 8812BU on bus 8 next to the MT7922.
# session.sh loads the test driver first; run as root. prep: the whole sequence, but no frame is handed to either. air: TRANSMITS up to 40 s from both: there alone, back alone, both at once with the MT7922 at 40 and 80 % load, round trips; with COPIES=1 instead up to 36 s: both at once at 80 % load, each answer sent once, twice, three times, 7 ms apart; with RIST=folder of ristsender and ristreceiver up to 33 s: 3 Mb/s through RIST (repeats of lost packets, 100 ms buffer), 15 s as it is and 15 s with 5 % of the frames thrown away at the far end; with TELEM=1 up to 32 s: telemetry, small plain UDP packets both ways at 1.5 Mb/s, each sent once, twice, three times. Owner's OK each time.
import glob, json, os, random, secrets, socket, struct, subprocess, sys, threading, time, numpy as np
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import link
MODE, OUT = sys.argv[1:3]; AIR = MODE == 'air'; IF = 'wlp2s0'; DEV = os.environ['DEVOURER_BUILD'] + '/'; D = glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76/nb5')[0]; RATE = 48
SA = bytes.fromhex('57427505d600'); link.HEAD = bytes.fromhex('08000000') + b'\xff' * 6 + SA + SA       # duplex only hands out frames from this address, and sends from it itself:
BACK = bytes.fromhex('aaaa0300000088b6')                                                                # the way back has a type of its own
PH = [('there alone', 5, .4, 0, 0), ('back alone', 5, 0, 100, 0), ('both, 40 % load', 12, .4, 100, 0), ('both, 80 % load', 12, .8, 100, 0), ('round trips', 5, 0, 0, 50)]      # name, s, load of the MT7922, packets/s back, round trips/s
if os.environ.get('COPIES') == '1': PH = [(f'both, 80 % load, answers {w}', 12, .8, 100, 0) for w in ('once', 'twice', 'three times')]
copies = 1; RIST = os.environ.get('RIST'); drop = 0; dice = random.Random(7); thrown = [0]; peer = []
if RIST: PH = [('RIST', 15, 0, 0, 0), ('RIST, 5 % thrown away', 15, 0, 0, 0)]
TELEM = os.environ.get('TELEM') == '1'                                                                   # telemetry: plain UDP, 80 bytes, 50 a second each way at once, 1.5 Mb/s on air both ways, every packet sent once, twice, three times
if TELEM: RATE = 12; PH = [(f'telemetry {w}', 10, 0, 50, 0) for w in ('once', 'twice', 'three times')]
if not AIR: PH = [(n, 1, *x) for n, _, *x in PH]
say = lambda *a: print(time.strftime('%T'), *a, flush=True); P = []; got = {'there': {}, 'back': {}, 'trip': {}}; sent = {'there': {}, 'back': {}, 'trip': {}}; end = threading.Event(); rc, log = 1, []
def nb5(v=None):
    if v is not None: open(D, 'w').write(str(v))
    a, t, m = open(D).read().split(); return int(a), int(t, 16), int(m, 16)
def start(name, cmd, word, **k):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, DEVOURER_PID='0xb812', DEVOURER_CHANNEL='161', DEVOURER_NB_BW='5', DEVOURER_STREAM_OUT='1', DEVOURER_RX_KEEP_CORRUPTED='1', DEVOURER_TX_PWR='0', DEVOURER_TX_RATE='6M', **k.pop('env', {})), **k); P.append(p); ok = threading.Event()
    def lines():
        with open(f'{OUT}/{name}.log', 'w') as f:
            for l in p.stdout:
                l = l.decode(errors='replace')
                if word in l: ok.set()
                if not l.startswith('{"ev":"rx.frame"'): f.write(l); f.flush()
                yield l
    return p, lines(), ok
def far():
    """duplex can't choose between two adapters of one kind, but takes one that is open already"""
    u = [u for u in glob.glob('/sys/bus/usb/devices/*/') if os.path.exists(u + 'idProduct') and open(u + 'idProduct').read().strip() == 'b812' and open(u + 'busnum').read().strip() != '8']
    if len(u) != 1: raise RuntimeError(f'{len(u)} 8812BUs besides the one on bus 8')
    n = [int(open(u[0] + x).read()) for x in ('busnum', 'devnum')]; fd = os.open('/dev/bus/usb/%03d/%03d' % tuple(n), os.O_RDWR)
    p, li, ok = start('far', [DEV + 'duplex', '--interval-ms', '0', str(fd)], 'channel set ch=161 bw=5 ', stdin=subprocess.PIPE, pass_fds=(fd,))
    def lines():                                                                                        # it always starts 20 MHz wide: its control record 3 (channel, offset, width code 5) makes that 5 MHz
        for l in li:
            if 'entering RX loop' in l: p.stdin.write(struct.pack('<I', 1 << 31 | 4) + bytes((3, 161, 0, 5))); p.stdin.flush()
            yield l
    return p, lines(), ok
def near(): return start('near', [DEV + 'rxdemo'], 'RX loop', env=dict(DEVOURER_USB_BUS='8', DEVOURER_USB_PORT='1'))
def udp(port=0): s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22); s.bind(('127.0.0.1', port)); s.settimeout(.1); return s
def back(write, stat, s=None):
    s = s or udp(5312); n = 0
    while not end.is_set():
        try: d = s.recv(65535)
        except socket.timeout: continue
        b = BACK + struct.pack('<IH', n, len(d)) + d; b = struct.pack('<I', len(b)) + b; write(b); n += 1; stat['sent'] = n
        for c in range(1, copies): threading.Timer(.007 * c, write, (b,)).start()                         # link.rx drops what it has already; at 10 ms they would queue behind the next answer
def thin(lines):
    for l in lines:
        if drop and l.startswith('{"ev":"rx.frame"') and dice.random() < drop: thrown[0] += 1
        else: yield l
def rist():
    """the sender next to the MT7922, the receiver at the far end; only once the 5 MHz mode is on: they send at once.
    RIST puts the PC's name (cname) and a network card's hardware address into its packets in clear text: hence the neutral name and the encryption.
    Its logs in OUT still hold the address, written without leading zeros: never publish them"""
    opt = '?buffer=100&rtt-min=5&cname=link&aes-type=128&secret=' + secrets.token_hex(16)
    u = {k: int(os.environ[v]) for k, v in (('user', 'SUDO_UID'), ('group', 'SUDO_GID')) if v in os.environ}; env = dict(os.environ, LD_LIBRARY_PATH=':'.join(glob.glob(RIST + '/../lib/*/'))); R = []
    for n, i, o in (('ristreceiver', 'rist://@127.0.0.1:5314' + opt, 'udp://127.0.0.1:5311'), ('ristsender', 'udp://@127.0.0.1:5320', 'rist://127.0.0.1:5310' + opt)):
        R.append(subprocess.Popen([f'{RIST}/{n}', '-p', '1', '-i', i, '-o', o], stdout=open(f'{OUT}/{n}.log', 'w'), stderr=subprocess.STDOUT, env=env, **u)); P.append(R[-1])
    time.sleep(1.5); return R
def again(write):
    def send(x):
        write(x)
        for c in range(1, copies): threading.Timer(.005 * c, write, (x,)).start()                    # not the 7 ms of the way back: copies of two packets that met would meet again
    return send
load = lambda k, n: random.Random(k).randbytes(n - 13)
def sink(port, way):
    s = udp(port); o = udp()
    while not end.is_set():
        try: d = s.recv(65535)
        except socket.timeout: continue
        t = time.monotonic_ns(); kind, k, t0 = struct.unpack('<BIQ', d[:13])
        if kind and way == 'there': o.sendto(d, ('127.0.0.1', 5312)); continue                          # a round trip: straight back
        w = 'trip' if kind else way; got[w].setdefault(k, (t - t0, d[13:] == load(k, sent[w].get(k, 13))))
def packet(kind, w, n): k = len(sent[w]); sent[w][k] = n; return struct.pack('<BIQ', kind, k, time.monotonic_ns()) + load(k, n)
def flow(secs, gap, make, port):
    s = udp(); t = t0 = time.monotonic()
    while t < t0 + secs: d = make(); s.sendto(d, ('127.0.0.1', port)); t += gap(len(d)); time.sleep(max(0, t - time.monotonic()))
try:
    f, fl, fr = far(); n, nl, nr = near(); sf, sn, st, sb = {}, {}, {}, {}; stop = threading.Event()
    send = link.raw(IF) if AIR else (lambda x: None); send = again(send) if TELEM else send; put = (lambda x: (f.stdin.write(x), f.stdin.flush())) if AIR else (lambda x: None)
    A, B = (udp(5310), udp(5312)) if RIST else (None, None)                                             # RIST answers to the address the packets came from: one socket an end
    for t, a in ((link.rx, (thin(fl), 5314 if RIST else 5311, sf, link.LLC, B)), (link.rx, (nl, peer if RIST else 5313, sn, BACK, A)), (sink, (5311, 'there')), (sink, (5313, 'back')), (back, (put, sb, B))): threading.Thread(target=t, args=a, daemon=True).start()
    tx = threading.Thread(target=link.tx, args=(send, RATE, 5310, stop, st, A, peer), daemon=True); tx.start()
    if not fr.wait(20) or not nr.wait(20): raise RuntimeError('the 8812BUs are not ready')
    time.sleep(.5); _, T0, M0 = nb5(); s = nb5(1); say('switched on: %d %08x %08x' % s); ON = (1, T0 | 10, M0 | 1 << 30)
    if s != ON: raise RuntimeError('did not take')
    R = rist() if RIST else []
    for name, secs, ld, bps, trips in PH:
        copies = 2 if 'twice' in name else 3 if 'three' in name else 1; r = random.Random(3); k0 = {w: len(sent[w]) for w in sent}; F = []; drop = .05 if 'thrown' in name else 0; c = lambda: np.array([st.get('sent', 0), sf.get('got', 0), thrown[0], sb.get('sent', 0), sn.get('got', 0)]); c0 = c()
        if ld: F.append((secs, lambda n: (link.air(link.frame(0, bytes(n), RATE)[1], RATE) + 450e-6) / ld * r.uniform(.6, 1.4), lambda: packet(0, 'there', 1400 if r.random() < .5 else r.randrange(60, 400)), 5310))
        if bps: F.append((secs, lambda n: 1 / bps, lambda: packet(0, 'back', 80 if TELEM else 60), 5312))
        if TELEM: F.append((secs, lambda n: r.uniform(.6, 1.4) / 50, lambda: packet(0, 'there', 80), 5310))      # uneven, or both ends would send at the same moments
        if RIST: F.append((secs, lambda n: n * 8 / 3e6, lambda: packet(0, 'there', 1316), 5320))
        if trips: F.append((secs, lambda n: 1 / trips, lambda: packet(1, 'trip', 60), 5310))
        F = [threading.Thread(target=flow, args=a, daemon=True) for a in F]; [x.start() for x in F]; [x.join() for x in F]; time.sleep(.4); e = dict(name=name, secs=secs)
        for w in sent:
            q = range(k0[w], len(sent[w])); g = [k for k in q if k in got[w]]
            if not q: continue
            ms = np.array([got[w][k][0] for k in g]) / 1e6; wrong = sum(not got[w][k][1] for k in g); e[w] = dict(sent=len(q), got=len(g), wrong=wrong, missing=[k - k0[w] for k in q if k not in got[w]][:300], bytes=sum(sent[w][k] for k in g))
            say(f'{name}, {secs} s, {w}: {len(g)} of {len(q)} packets arrived ({100 * (1 - len(g) / len(q)):.1f} % lost), {wrong} wrong, {e[w]["bytes"] * 8 / secs / 1e6:.2f} Mb/s' + (f'; ms: median {np.median(ms):.1f}, 99 % {np.percentile(ms, 99):.1f}, worst {ms.max():.1f}' if g else ''))
        if RIST: e['frames'] = v = [int(x) for x in c() - c0]; say(f'  frames there: {v[0]} sent, {v[1]} arrived, {v[2]} thrown away, {v[0] - v[1] - v[2]} lost; back: {v[3]} sent, {v[3] - v[4]} lost')
        log.append(e)
        if any(p.poll() is not None for p in R): raise RuntimeError('RIST has ended')
        if (s := nb5()) != ON: raise RuntimeError(f'the registers did not stay: {s}')
        if any(x['wrong'] for x in e.values() if isinstance(x, dict)): raise RuntimeError('wrong data')
        if AIR and len(log) < 3 and any(not x['got'] for x in e.values() if isinstance(x, dict)): raise RuntimeError('nothing arrived')
        if not AIR and any(x['got'] for x in e.values() if isinstance(x, dict)): raise RuntimeError('something arrived, though nothing was sent')
    say('handed over', st, sb, '; received there', sf, 'back', sn); rc = 0
except Exception as e: say('STOPPED:', type(e).__name__, e)
finally:
    if 'tx' in globals(): stop.set(); tx.join(1); time.sleep(.1)                                        # no frame may come while the mode goes off
    try:
        if nb5()[0]: s = nb5(0); say('switched off: %d %08x %08x' % s); rc = rc if s[0] == 0 else 1
    except Exception as e: say('SWITCHING OFF FAILED:', e); rc = 1
    end.set(); time.sleep(.2)
    for p in P:
        try: p.stdin.close() if p.stdin else p.terminate()
        except OSError: pass                                                                            # it has died already
    for p in P:
        try: p.wait(8)
        except subprocess.TimeoutExpired: p.kill(); say('had to kill a helper')
    json.dump(dict(log=log), open(OUT + '/two.json', 'w'))
sys.exit(rc)
