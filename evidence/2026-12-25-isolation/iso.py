# TRANSMITS at 5805 MHz, chain 0; needs the owner's OK each time. How deaf does an RTL8812BU next to the card get on ANOTHER channel while the card sends?
#   sudo [DRY=1] python3 -I iso.py REPO RXTEST BUS,BUS OUTDIR        SDR mode up with SDR_TX=1 SDR_TX_FAST=1 (DRY=1: without SDR_TX)
# Both receivers listen on one channel at one gain, 0.6 s before, during and after a burst of 0.6 s (1.6 MHz wide, lowest hardware step; the last four +6 dB).
# Judged by the noise floor (median over time and frequency, so short traffic of others doesn't count) and by samples at the limit: a floor that
# rises hides weak signals; one that falls means the receiver is overloaded. 16 bursts, 9.6 s in all. First and last it looks at 5805 MHz.
import json, os, signal, subprocess, sys, time
import numpy as np
REPO, RXT, UB, OUT = sys.argv[1:5]; sys.path[:0] = [REPO + '/tools', REPO + '/evidence/2026-12-18-tx']
import sdr_tx as T, tx_null as N, bench as B
DBG = '/sys/kernel/debug/mt7921_sdr/'; dry = os.environ.get('DRY') == '1'; UB = UB.split(','); TOP = 7.5e6; SECS = .6
PLAN = [(mhz, g, 0) for mhz in (5180, 5500, 5700, 2437) for g in (0, 20, 40)] + [(mhz, 40, 6) for mhz in (5180, 5500, 5700, 2437)]
def say(*a): print(time.strftime('%T'), *a, flush=True)
class Rx:
    """both receivers on MHZ at gain G; stopped in any case, recordings deleted unless kept"""
    def __init__(s, mhz, g): s.mhz, s.g, s.p = mhz, g, []; s.path = {b: f'{OUT}/r-{b}' for b in UB}
    def __enter__(s):
        t = time.time()
        try:
            for b in UB: s.p.append(subprocess.Popen([RXT, '--pid', '0xb812', '--bus', b, '--port', '1', '--freq', str(s.mhz * 1000000), '--rate', '2', '--gain', str(s.g), '--seconds', '14', '--rec', s.path[b], '--rec-format', 'u64'], stdout=open(s.path[b] + '.log', 'w'), stderr=subprocess.STDOUT))
            for b in UB: s.wait(b, t)
        except BaseException: s.__exit__(); raise
        return s
    def __exit__(s, *_):
        for p in s.p:
            if p.poll() is None: p.send_signal(signal.SIGINT)
        for p in s.p:
            try: p.wait(8)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        for b in UB:
            for e in ('.u64', '.banks', '.json'):
                if os.path.exists(s.path[b] + e): os.unlink(s.path[b] + e)
    def wait(s, b, t):
        end = time.time() + 7
        while time.time() < end:
            try:
                r = N.Recording(s.path[b])
                if r.n and r.t[-1] > t: return r
            except (OSError, ValueError): pass
            time.sleep(.05)
        raise RuntimeError(f'receiver {b} does not run: ' + open(s.path[b] + '.log').read()[-200:])
def floor(r, t0, t1):
    """noise floor (dB, any reference), share of samples at the limit, mean level (dBFS)"""
    i, j = np.searchsorted(r.t, [t0, t1]); k = np.arange(i, j - 1, max(1, (j - i) // 400)); w = np.hanning(1024); P, top, lev = [], [], []
    for a in k: z = r.z(a, a + 1).ravel(); top.append(np.mean(np.maximum(abs(z.real), abs(z.imag)) > .98)); lev.append(np.mean(abs(z) ** 2)); z = z - z.mean(); P.append(np.mean(abs(np.fft.fft(z[:len(z) // 1024 * 1024].reshape(-1, 1024) * w, axis=1)) ** 2, 0))
    f = abs(np.fft.fftfreq(1024, 1 / N.FS)); P = np.array(P)[:, (f > .3e6) & (f < 8e6)]; return float(N.db(np.median(P))), float(np.mean(top)), float(N.db(np.mean(lev)))
def channel(first=None):
    with Rx(5800, 0) as rx: t = time.time(); r = rx.wait(UB[0], t + .8); i, j = np.searchsorted(r.t, [t, t + .8]); why = N.busy(r, i, j, 0.); l = N.line(r, i, j)
    return why or (f'a carrier is left, {l - first:.0f} dB over before' if first is not None and l > first + 6 else None), l
def main():
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry or open('/sys/module/mt7921e/parameters/sdr_tx_fast').read().strip() != 'Y': sys.exit('SDR_TX or SDR_TX_FAST is not as it should be')
    signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped')); os.makedirs(OUT, exist_ok=True); open(DBG + 'tx_dry', 'w').write('NY'[dry]); os.sched_setaffinity(0, T.quiet_cpus()); R = []; rc = 1; say('dry' if dry else 'ON AIR')
    s = T.Shaper(T.ratio(2.5e6, 7530000)); x = B.wave(int(SECS * 2.5e6 / 2 / B.N)) * 63.99; x = s(np.round(np.stack([x.real, x.imag], 1)).astype('<i2').tobytes(), last=True)
    try:
        why, l0 = channel()
        if why: raise RuntimeError(f'5805 MHz: {why}; nothing sent')
        for mhz, g, d in PLAN:
            with Rx(mhz, g) as rx:
                gain, left = T.level(d); assert left == 0; time.sleep(SECS + .1)
                if open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('tx_dry')
                t0 = time.time(); r = T.stream([x], TOP, gain); t1 = time.time()
                if r['end'] != 1 or r['errno'] or r['cuts'] or r['gaps']: raise RuntimeError(f'not sent as it should be: {r}')
                time.sleep(SECS + .1); o = dict(mhz=mhz, gain=g, db=d)
                for b in UB: q = rx.wait(b, t1 + SECS); o[b] = [floor(q, *v) for v in ((t0 - SECS, t0 - .05), (t1 - SECS + .05, t1 - .05), (t1 + .05, t1 + SECS))]
            R.append(o); say(f'{mhz} MHz, gain {g:2d}, sent at {d:+d} dB:', '; '.join(f'receiver {b}: floor {o[b][1][0] - o[b][0][0]:+.1f} dB while sending ({o[b][2][0] - o[b][0][0]:+.1f} after), at the limit {100 * o[b][1][1]:.2f} %, level {o[b][0][2]:.0f} -> {o[b][1][2]:.0f} dBFS' for b in UB))
        why, _ = channel(l0)
        if why: why, _ = channel(l0)
        if why: raise RuntimeError(f'5805 MHz is not quiet afterwards: {why}. If in doubt: tools/sdr-down.sh')
        rc = 0; say('5805 MHz quiet afterwards')
    except (RuntimeError, OSError) as e: say('STOPPED:', e)
    finally: json.dump(R, open(OUT + '/iso.json', 'w'))
    sys.exit(rc)
if __name__ == '__main__': main()
