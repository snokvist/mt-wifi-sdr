# (16/15: 5.333 MS/s is exactly 24 cycles a sample. Other rates tried, also whole cycles, had 4 to 6 dB more error, and 7/6 was 66 ppm off as well, which spoiled every long packet.)
# far5.py with load: every 5th packet is a report (100 bytes, QPSK 1/2), the others are 1500 and 100 bytes in 16-QAM 3/4.
# The Radxa's end of the two-way link, started by link8.py through ssh, as root, SDR mode up. Hears the PC (8812BU) and sends PER packets a second with the MT7921: each has
# the newest report of the PC's frequency. Its own frequency it takes from the PC's packets that begin with FREQ. All that goes by radio; ssh only starts, stops and logs.
#   python3 far5.py TOOLS RX_CHANNEL TX_MHZ DIR SHIFT_KHZ [dry]     TRANSMITS from "go" to "stop" on stdin unless dry; needs the owner's OK each time
import hashlib, json, os, queue, signal, struct, subprocess, sys, threading, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, sys.argv[1]]; import numpy as np, follow, wifi_c as X, sdr_tx as T
ch, mhz, out, shift = sys.argv[2], int(sys.argv[3]), sys.argv[4], float(sys.argv[5]); DRY = sys.argv[6:] == ['dry']; PER = int(os.environ.get('PER', '100')); POWER = int(os.environ.get('POWER', '51')); RMCS = os.environ.get('RMCS', 'qam34'); UP, DN, FS = 16, 15, 5e6; RATE = FS * UP / DN; D = '/sys/kernel/debug/mt7921_sdr/tx_dry'
P = '/sys/module/mt7921e/parameters/'
if (open(P + 'sdr_tx').read().strip() == 'N') != DRY or open(P + 'sdr_tx_fast').read().strip() != 'Y': sys.exit('SDR mode is not as it should be')
CARD = [open(f'/sys/class/ieee80211/{p}/macaddress').read() for p in os.listdir('/sys/class/ieee80211') if os.path.realpath(f'/sys/class/ieee80211/{p}/device/driver').endswith('/mt7921e')]
LAST = H + '/lo-last-' + hashlib.sha256((CARD or [''])[0].encode()).hexdigest()[:8]          # ppm this card needed at its last start, against this partner: hardly changes, but moves by 2 ppm as the cards warm up
try: LO0 = float(open(LAST).read()) * mhz / 1e3
except (OSError, ValueError): LO0 = 0.
LO0 = LO0 if abs(LO0) <= 100 else 0.          # (also for nan)
open(D, 'w').write('NY'[DRY]); os.makedirs(out, exist_ok=True); L, F = follow.Listener(), follow.Follower(shift, LO0); K = threading.Lock(); O = threading.Lock(); n = [0, 0]; rep = [b'']; go, stop, both = threading.Event(), threading.Event(), threading.Event(); S = []; res = []
def say(*a):
    with O: print(*a, flush=True)
def packet(body, cfo, evm=None):
    """a good packet of the PC"""
    with K:
        L.packet(cfo, evm)
        if body[4:8] == b'FREQ': F.report(body[8:100].rstrip(b' \0'), time.monotonic())          # (4 bytes of FCS follow)
IF = None
for d in os.listdir('/sys/bus/usb/devices'):
    p = '/sys/bus/usb/devices/' + d
    if os.path.exists(p + '/idProduct') and open(p + '/idVendor').read().strip() == '0bda' and open(p + '/idProduct').read().strip() == 'b812': IF = d; bus = open(p + '/busnum').read().strip()
if not IF: sys.exit('no 8812BU')
env = dict(os.environ, DEVOURER_PID='0xb812', DEVOURER_USB_BUS=bus, DEVOURER_USB_PORT=IF.split('-')[1], DEVOURER_CHANNEL=ch, DEVOURER_NB_BW='5', DEVOURER_STREAM_OUT='1', DEVOURER_RX_KEEP_CORRUPTED='1', DEVOURER_RX_DUMP_ALL='1')
rx = subprocess.Popen([H + '/rxdemo'], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); signal.signal(signal.SIGTERM, lambda *_: (stop.set(), rx.terminate()))
def tail():
    with open(out + '/chip.log', 'w') as f:
        for l in rx.stdout:
            t = time.monotonic(); f.write(f'{t:.6f} {l}')
            if l.startswith('{"ev":"rx.frame"'):
                n[0] += 1
                if '"crc":0' in l and (e := json.loads(l))['sa'] == follow.SA: n[1] += 1; packet(bytes.fromhex(e['body']), e['cfo'], e['evm'][0])
            if 'entering RX loop' in l: say('ready')
SPOIL = int(os.environ.get('SPOIL', '0')); NOISE = np.random.default_rng(3)
FILL = np.random.default_rng(8).bytes(1500); TX = X.Sender(UP, DN, np.load(H + f'/taps-{UP}-{DN}.npy')); C_ = []; k_ = 0; t_ = None
def packets():
    global k_, t_
    go.wait(); t_ = t_ or time.monotonic()
    while not stop.is_set():
        if (w := t_ - time.monotonic()) > 0: stop.wait(w); continue
        with K:
            if both.is_set() and F.retune(): say('tuned', F.lo); return
            if both.is_set() and F.renew(time.monotonic()): say('new start: poor at the other end'); return
        t_ += 1 / PER; k = k_; k_ += 1; now = time.monotonic()
        with K:
            r = L.report(now); rep[0] = r or rep[0]
            if both.is_set(): F.packet(now); F.tick(now)          # (while we send alone no report can come: no search)
            f = F.shift; lo = F.lo
        n_ = 100 if k % 5 in (0, 2, 4) else 1500; b = struct.pack('<I', k) + (b'FREQ' + rep[0].ljust(92) if k % 5 == 0 else FILL[:n_ - 4])
        y = TX.packet(b, k, 1 + k % 127, 'qpsk12' if k % 5 == 0 else RMCS, f, 250, 250); S.append((now, k, f + lo, rep[0].decode()))
        if len(res) < SPOIL: z = np.frombuffer(y, '<i2') if isinstance(y, (bytes, bytearray)) else np.asarray(y); y = np.clip(np.round(z + NOISE.normal(0, z.std() * 10 ** (-17 / 20), z.shape)), -32767, 32767).astype('<i2').tobytes()          # test: a poor start, made on purpose
        if DRY and k % 5 == 0: say('air', b.hex(), f + lo)
        C_.append((time.monotonic() - now, n_)); yield y
def send():
    go.wait()
    if stop.is_set(): return
    os.sched_setaffinity(0, T.quiet_cpus())
    while not stop.is_set():
        r = T.stream(packets(), RATE, POWER, mhz=mhz + F.lo / 1e3); res.append(r); say('sent', json.dumps(r))
        if r['end'] != 1: break
TX.packet(bytes(1500), 0); th = [threading.Thread(target=tail), threading.Thread(target=send)]; [t.start() for t in th]
try:
    for l in sys.stdin:
        w = l.split()
        if l.startswith('ping '): say('pong', w[1], f'{time.monotonic():.6f}')
        if l.startswith('go'): go.set()
        if l.startswith('both'): both.set()
        if l.startswith('stop'): stop.set(); th[1].join(6)
        if l.startswith('air ') and DRY: packet(bytes.fromhex(w[1]), int(w[2]))
finally:
    stop.set(); go.set(); th[1].join(12); rx.terminate()
    try: rx.wait(8)
    except subprocess.TimeoutExpired: rx.kill(); rx.wait()
    th[0].join(5); json.dump(dict(sent=S, res=res, computing=C_, power=POWER, rmcs=RMCS), open(out + '/sent.json', 'w')); open(D, 'w').write('Y')
    if not DRY and F.cold is not None: open(LAST, 'w').write(f'{F.cold / mhz * 1e3:.2f}')
    try: say(f'end {n[0]} frames, {n[1]} good, {len(S)} sent')
    except OSError: pass
