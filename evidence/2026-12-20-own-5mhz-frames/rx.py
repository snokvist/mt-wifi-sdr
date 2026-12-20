# mt-wifi-sdr evidence, rx.py prep|air|ctl OUT : can the MT7922 receive 5 MHz Wi-Fi frames? Listening settings of the test driver (debugfs nb5_rx), 5805 MHz; the MT7922 sends nothing. session.sh loads the driver first.
# prep: no sender. ctl: no sender either, on the channel FREQ (MHz) with other people's 20 MHz Wi-Fi: does it listen at all? Only counts frames. air: an 8812BU (bus 1) TRANSMITS 7 x 40 frames at 1.5 Mb/s on air, lowest power, about 1.1 s in all; the other one (bus 8) listens as a witness. Owner's OK each time.
import glob, json, os, random, socket, struct, subprocess, sys, threading, time
MODE, OUT = sys.argv[1:3]; IF = 'wlp2s0'; DEV = os.environ['DEVOURER_BUILD'] + '/'; D = glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76/nb5_rx')[0]; SA = bytes.fromhex('57427505d600')
NAMES = {7: 'as it is', 1: "firmware's width code 4", 2: "firmware's width code 5", 3: 'clock / 4', 4: 'clock / 8', 5: 'clock / 4, class 4', 6: 'clock / 4, class 5'}; COL = ('mode', 'tick', 'detected', 'header', 'good', 'sig_err', 'fcs_err')
say = lambda *a: print(time.strftime('%T'), *a, flush=True); P = []; ready = set(); got = []; rc, log = 1, []
def follow(n, p, word):
    with open(f'{OUT}/{n}.log', 'w') as f:
        for l in p.stdout:
            f.write(l); f.flush()
            if word in l: ready.add(n)
def start(n, cmd, word, bus, **env):
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE if n == 'tx' else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=False if n == 'tx' else True, env=dict(os.environ, DEVOURER_PID='0xb812', DEVOURER_USB_BUS=bus, DEVOURER_USB_PORT='1', DEVOURER_CHANNEL='161', DEVOURER_NB_BW='5', **env)); P.append(p)
    if n == 'tx': import io; p.stdout = io.TextIOWrapper(p.stdout, errors='replace')
    threading.Thread(target=follow, args=(n, p, word), daemon=True).start(); return p
def rd(): w = open(D).read().split(); return int(w[0]), dict(zip(COL, (int(x, 16) for x in w[1:])))
def wr(n): open(D, 'w').write(str(n))
FQ = os.environ.get('FREQ', '5805') if MODE == 'ctl' else '5805'
def freq(): [subprocess.run(['iw', 'dev', IF, 'set', 'freq', f, 'HT20'], check=True, timeout=10) for f in ('5785' if FQ > '5' else '2437' if FQ != '2437' else '2462', FQ)]
body = lambda k, size: struct.pack('<I', k) + random.Random(k).randbytes(size - 32)                   # with 24 bytes of header and 4 of checksum: size
def hear():
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)); s.bind((IF, 0)); s.settimeout(.2)
    while not done:
        try: b = s.recv(4096)
        except socket.timeout: continue
        except OSError: break
        got.append((time.time(), b))
done = False; h0 = None
try:
    if MODE == 'ctl': freq()
    n, h0 = rd(); say('as found:', ' '.join(f'{k} {v:08x}' for k, v in h0.items()))
    if n or h0['mode'] & 0xef000000 != 0x80000000: raise RuntimeError('not as it should be')
    if MODE == 'air':
        start('witness', [DEV + 'rxdemo'], 'entering RX loop', '8', DEVOURER_STREAM_OUT='1')
        tx = start('tx', [DEV + 'txdemo'], 'DEVOURER_TX_STDIN', '1', DEVOURER_TX_STDIN='1', DEVOURER_TX_PWR='0', DEVOURER_TX_RATE='6M', DEVOURER_TX_GAP_US='0'); t = time.time()
        while len(ready) < 2:
            if time.time() > t + 20 or any(p.poll() is not None for p in P): raise RuntimeError(f'ready: {sorted(ready)}')
            time.sleep(.05)
        time.sleep(1)
    threading.Thread(target=hear, daemon=True).start(); k = 0
    for m in (7, 1, 2, 3, 4, 5, 6) + ((7,) if MODE == 'ctl' else ()):
        wr(m)
        if m in (1, 2): freq()
        time.sleep(.2); _, r = rd(); time.sleep(.5); _, idle = rd(); k0, t0 = k, time.time()
        if MODE == 'air':
            for i in range(40):
                size, a = ((200, 1.17e-3), (1000, 5.44e-3))[i % 3 == 2]; b = body(k, size); tx.stdin.write(struct.pack('<I', len(b)) + b); tx.stdin.flush(); k += 1; time.sleep(a * 1.5)
        time.sleep(1.2 if MODE == 'ctl' else .3); q, c = rd(); t1 = time.time()
        say(f'{NAMES[m]}: ' + ' '.join(f'{x} {r[x]:08x}' for x in ('mode', 'tick')) + f'; counters before: ' + ' '.join(f'{x} {idle[x] >> 16}' for x in COL[2:]) + (f'; after sending: ' + ' '.join(f'{x} {c[x] >> 16}' for x in COL[2:]) if MODE == 'air' else ''))
        log.append(dict(m=m, name=NAMES[m], k0=k0, k1=k, t0=t0, t1=t1, regs=r, idle=idle, c=c))
        if m == 2: wr(7); freq()
    rc = 0
except Exception as x: say('STOPPED:', type(x).__name__, x)
finally:
    for p in P[::-1]:
        if p.stdin: p.stdin.close()
        try: p.wait(4)
        except subprocess.TimeoutExpired: p.terminate()
    for p in P:
        try: p.wait(8)
        except subprocess.TimeoutExpired: p.kill(); say('had to kill a helper')
    try:
        wr(0); time.sleep(.1); n, r = rd(); back = n == 0 and all(r[x] == h0[x] for x in COL[:2]); say('all settings back:', back); rc = rc if back else 1
    except Exception as x: say('SETTINGS NOT BACK:', x); rc = 1
    done = True; time.sleep(.3)
W = {}
if MODE == 'air' and os.path.exists(OUT + '/witness.log'):
    for l in open(OUT + '/witness.log'):
        if l.startswith('{"ev":"rx.frame"'):
            try: e = json.loads(l)
            except ValueError: continue
            b = bytes.fromhex(e['body'])
            if not e['crc'] and len(b) >= 4: W[struct.unpack('<I', b[:4])[0]] = b
for s in log:
    ours, others = set(), 0
    for t, b in got:
        if s['t0'] <= t <= s['t1']:
            f = b[struct.unpack('<H', b[2:4])[0]:]; k = struct.unpack('<I', f[24:28])[0] if len(f) >= 28 and f[10:16] == SA else -1
            if s['k0'] <= k < s['k1'] and f[24:100] == body(k, 1000 if (k - s['k0']) % 3 == 2 else 200)[:76]: ours.add(k)
            else: others += 1
    say(f"RESULT {s['name']}: MT7922 got {len(ours)} of {s['k1'] - s['k0']} (witness 8812BU: {sum(s['k0'] <= k < s['k1'] for k in W)}), other frames {others}")
json.dump(log, open(OUT + '/log.json', 'w')); sys.exit(rc)
