# TRANSMITTER OFF (this build cannot switch it on). How long may the feeder be held up (every 200th look), by the size of a refill?   stall21.py TOOLS SECONDS RATE:ARM:QUIET:w|p:US,US,...
#  w: the writer always has more ready; p: packets of 0.4 ms with pauses of 0.4 ms, written 2 ms ahead at most
import fcntl, os, struct, subprocess, sys, time; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
D = '/sys/kernel/debug/mt7921_sdr/'; put = lambda n, v: open(D + n, 'w').write(str(v)); get = lambda n: int(open(D + n).read()); put('tx_dry', 'Y'); X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes(); S = float(sys.argv[2])
def cont(rate): n = int(rate * S) * 4; return (X[:min(len(X), n - k)] for k in range(0, n, len(X)))
def pack(rate):
    n = int(rate * .4e-3) * 4; t0 = time.monotonic(); k = 0
    while k * .8e-3 < S:
        w = t0 + k * .8e-3 - time.monotonic()
        if w > 0: time.sleep(w)
        yield X[:n]; k += 1
for c in sys.argv[3:]:
    rate, arm, quiet, kind, uss = c.split(':'); rate = float(rate) * 1e6; put('dplay_arm', arm); put('dplay_quiet', quiet); out = []
    for us in uss.split(','):
        put('dplay_stall', us); n0 = get('dplay_stalls'); t0 = time.time(); r = T.stream((cont if kind == 'w' else pack)(rate), rate); n = get('dplay_stalls') - n0; time.sleep(.05); bad = subprocess.run(['journalctl', '-k', '--since', f'@{t0:.3f}', '-o', 'cat'], capture_output=True, text=True).stdout.count('did not play'); out.append(('WRONG SUM ' if bad else '') + f'{us} us: {r["cuts"]} of {n} cut' + (f', gaps {r["gaps"]}' if kind == 'w' and r['gaps'] else '') + (f', late {r["late"]}' if r['late'] else ''))
    print(f'{rate / 1e6} MS/s, refills of {arm}, silence below {quiet}, {"steady" if kind == "w" else "packets"}: ' + '; '.join(out) + f' | a refill takes {get("dplay_feedns") / 1e3:.0f} us, low {r["ring_low"]}', flush=True)
for n, v in dict(dplay_arm=2048, dplay_quiet=3, dplay_stall=0).items(): put(n, v)
