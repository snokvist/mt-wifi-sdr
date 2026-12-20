# mt-wifi-sdr evidence, arq.py srt|rist BUFFER_MS LOSS_THERE LOSS_BACK PORT BIN : repeats of lost packets by existing programs over a SIMULATED 5 MHz link, no radio. Losses as fractions, e.g. .05.
# 3 Mb/s of data in packets of 1316 bytes for 14 s through srt-live-transmit or ristsender/ristreceiver (folder BIN; Ubuntu's srt-tools 1.5.4, rist-tools 0.2.11). Both directions share one channel with the real link's air times
# (there 6, back 1.5 Mb/s on air); packets are lost at random, one by one. Uses UDP ports PORT to PORT + 3 and writes KIND-PORT.log and .json into the current folder: run it outside the repository, RIST's logs contain the PC's name and a network card's hardware address.
import heapq, json, os, random, select, socket, struct, subprocess, sys, threading, time, numpy as np
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import link
KIND, BUF, LT, LB, P, BIN = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), sys.argv[6]; RATE, SECS, N = 3e6, float(os.environ.get('SECS', 14)), 1316; L = '127.0.0.1'
def udp(p=0): s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 21); s.bind((L, p)); return s
stop = False; st = dict(there=0, back=0, back_bytes=0, long=0, full=0, busy=0.); q = random.Random(P)
def channel():
    near, far = udp(P + 1), udp(); app = None; h = []; free = 0; i = 0
    while not stop:
        now = time.monotonic()
        while h and h[0][0] <= now: _, _, s, d, a = heapq.heappop(h); s.sendto(d, a)
        for s in select.select([near, far], [], [], max(0, min(.05, h[0][0] - now)) if h else .05)[0]:
            d, a = s.recvfrom(65535); now = time.monotonic(); w = s is near
            if w: app = a
            if len(d) > link.MAX: st['long'] += 1; continue
            t = link.air(link.frame(0, d, 48 if w else 12)[1], 48 if w else 12) + 450e-6
            if free - now > .2: st['full'] += 1; continue
            free = max(now, free) + t; st['busy'] += t; st['there' if w else 'back'] += 1; i += 1
            if not w: st['back_bytes'] += len(d)
            if q.random() >= (LT if w else LB): heapq.heappush(h, (free, i, *((far, d, (L, P + 2)) if w else (near, d, app))))
load = lambda k: random.Random(k).randbytes(N - 12); got = {}; sent = {}; wrong = [0]
def sink():
    s = udp(P + 3); s.settimeout(.1)
    while not stop:
        try: d = s.recv(65535)
        except socket.timeout: continue
        t = time.monotonic_ns(); k, t0 = struct.unpack('<IQ', d[:12]); wrong[0] += d[12:] != load(k); got.setdefault(k, t - t0)
b = str(BUF)
if KIND == 'srt': cmd = [[BIN + '/srt-live-transmit', f'srt://{L}:{P + 2}?mode=listener&latency={b}', f'udp://{L}:{P + 3}'], [BIN + '/srt-live-transmit', f'udp://{L}:{P}?mode=listener', f'srt://{L}:{P + 1}?mode=caller&latency={b}']]
else: cmd = [[BIN + '/ristreceiver', '-p', '1', '-i', f'rist://@{L}:{P + 2}?buffer={b}&rtt-min=5', '-o', f'udp://{L}:{P + 3}'], [BIN + '/ristsender', '-p', '1', '-i', f'udp://@{L}:{P}', '-o', f'rist://{L}:{P + 1}?buffer={b}&rtt-min=5']]
T = [threading.Thread(target=f, daemon=True) for f in (channel, sink)]; [t.start() for t in T]; log = open(f'{KIND}-{P}.log', 'w'); pr = [subprocess.Popen(c, stdout=log, stderr=log) for c in cmd]
try:
    time.sleep(1.5); s = udp(); t0 = t = time.monotonic(); k = 0
    while t < t0 + SECS: sent[k] = t - t0; s.sendto(struct.pack('<IQ', k, time.monotonic_ns()) + load(k), (L, P)); k += 1; t += N * 8 / RATE; time.sleep(max(0, t - time.monotonic()))
    time.sleep(1); alive = [p.poll() is None for p in pr]
finally: stop = True; [p.terminate() for p in pr]; [p.wait(5) for p in pr]; [t.join() for t in T]
w = [k for k in sent if 3 <= sent[k] < SECS - .5]; g = [k for k in w if k in got]; ms = np.array([got[k] for k in g] or [0]) / 1e6
F = min((sent[k] for k in got), default=-1); run = []
for k in sent:
    if k in got or sent[k] < F or sent[k] > SECS - .5: continue
    if run and k == run[-1][-1] + 1: run[-1].append(k)
    else: run.append([k])
big = max(run, key=len, default=[])
json.dump(dict(kind=KIND, buf=BUF, lt=LT, lb=LB, first=F, lost=sum(map(len, run)), of=sum(F <= x <= SECS - .5 for x in sent.values()), longest=len(big), at=sent[big[0]] if big else None, wrong=wrong[0], median=float(np.median(ms)), worst=float(ms.max()), there=st['there'] / SECS, back=st['back'] / SECS, busy=st['busy'] / SECS, alive=all(alive), long=st['long'], full=st['full']), open(f'{KIND}-{P}.json', 'w'))
print(f'{KIND:4s} {BUF:4d} ms, lost there {LT * 100:4.1f} %, back {LB * 100:4.1f} %: left over {len(w) - len(g):4d} of {len(w)} ({100 * (1 - len(g) / len(w)):6.2f} %), wrong {wrong[0]}; delay ms median {np.median(ms):5.1f}, worst {ms.max():5.1f}; a second: {st["there"] / SECS:4.0f} there (data {RATE / 8 / N:.0f}), {st["back"] / SECS:4.0f} back of {st["back_bytes"] / max(1, st["back"]):3.0f} bytes; channel {100 * st["busy"] / SECS:.0f} % full; too long {st["long"]}, overflow {st["full"]}, both alive {all(alive)}', flush=True)
