# As live3.py, without GNU Radio: UDP packets on 127.0.0.1:5200 -> 802.11 frames (wifi_c.py) -> 7.5 MS/s -> the card, each in one write. Reports of the other end on 5201.
#   python3 -I fast.py TOOLS MHZ SHIFT_KHZ radio | file OUT     radio: TRANSMITS unless the driver's tx_dry is Y; needs the owner's OK each time.  file: only the times (UDP in -> samples ready)
import os, signal, socket, sys, threading, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, sys.argv[1]]; import numpy as np, follow, wifi_c as X, sdr_tx as T
MHZ, MODE = int(sys.argv[2]), sys.argv[4]; FS = 5e6; PAD = np.zeros(500, np.complex64); MCS = os.environ.get('MCS', 'qpsk12'); F = follow.Follower(float(sys.argv[3])); K = threading.Lock(); N = np.arange(65536); U = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); U.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 21); U.bind(('127.0.0.1', 5200)); U.settimeout(.2); stop = threading.Event(); LOG = []
r = T.ratio(FS, 7530000); RATE = int(FS * r)
def listen():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(('127.0.0.1', 5201)); s.settimeout(.05)
    while True:
        try: d = s.recv(2000)
        except TimeoutError: d = None
        with K:
            if d: F.report(d, time.monotonic())
            F.tick(time.monotonic())
TX = X.Sender(r.numerator, r.denominator, np.load(H + f'/taps-{r.numerator}-{r.denominator}.npy'))
k = 0; last = None
def go():
    while not stop.is_set():          # again after each tuning; packets that come meanwhile wait in the socket
        r = T.stream(packets(), RATE, 0, mhz=MHZ + F.lo / 1e3); print('stream', r, flush=True)
        if r['end'] != 1: break
    print('stopped', flush=True)
def packets():
    global k, last
    while not stop.is_set():
        with K:
            if F.retune(): print(f'tuned {time.monotonic():.3f} {F.lo:+.1f} kHz', flush=True); return
        try: d = U.recv(2000)
        except TimeoutError: continue
        t = time.monotonic()
        with K: F.packet(t); f = F.shift
        if f + F.lo != last: last = f + F.lo; print(f'shift {t:.3f} {k + 1} {last:.3f}', flush=True)
        y = TX.packet(d, k, 1 + k % 127, 'qpsk12' if d[4:8] == b'FREQ' else MCS, f, 0, 500); LOG.append((t, time.monotonic(), int.from_bytes(d[:4], 'little'))); k += 1; yield y
for g in (signal.SIGTERM, signal.SIGINT): signal.signal(g, lambda *_: stop.set())
TX.packet(bytes(1500), 0); threading.Thread(target=listen, daemon=True).start()
if MODE == 'radio': os.sched_setaffinity(0, T.quiet_cpus()); print('running', flush=True); go()
else:
    with open(sys.argv[5], 'wb') as f: [f.write(y) for y in packets()]
import json; json.dump(LOG, open(os.environ.get('FASTLOG', '/dev/null'), 'w'))
