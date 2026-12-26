# The traffic of step 4: numbered UDP packets of 100 and 1500 bytes to live.py.  python3 -I send.py LOG.json spaced N | mix SECONDS      (no radio code here)
import json, os, random, socket, sys, time
RND = {}
def payload(k, n): return k.to_bytes(4, 'little') + random.Random(k).randbytes(n - 4)
AIR = {100: .43e-3 + .1e-3, 1500: 4.18e-3 + .1e-3}                       # on air, with the pause
if __name__ == '__main__':
    log, mode, a = sys.argv[1], sys.argv[2], float(sys.argv[3]); s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); r = random.Random(4); L = []; t = t0 = time.monotonic() + .05; k = 0
    while (k < a if mode == 'spaced' else t < t0 + a):
        n = 1500 if r.random() < .3 else 100; part = 0 if mode == 'spaced' else int((t - t0) / a * 4); d = payload(k, n)
        while (w := t - time.monotonic()) > 0: time.sleep(max(0, w - 1e-4) if w > 2e-4 else 0)
        L.append((time.monotonic(), n, part)); s.sendto(d, ('127.0.0.1', 5200)); k += 1
        t += .02 if mode == 'spaced' else AIR[n] / (.5, .85)[part % 2] * r.uniform(.5, 1.5)      # quarters: half the air time used, 85 %, half, 85 %
    json.dump(L, open(log, 'w')); print(f'{k} packets in {time.monotonic() - t0:.2f} s')
