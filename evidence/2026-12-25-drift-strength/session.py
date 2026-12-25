# TRANSMITS at 5805 MHz, chain 0; needs the owner's OK each time, for the strength steps an OK that names them. SDR mode up with SDR_TX=1 SDR_TX_FAST=1, tools/tx_null.py run before.
#   sudo [DRY=1] python3 -I session.py drift|strength REPO RXTEST BUS[,BUS] OUTDIR        RTL8812BUs at 5800 MHz, 0 dB of gain; strength also takes RXGAIN
# drift: how far does the carrier move after a calibration? 1 s of tone (lowest step) after 0, 10, 30, 60 and 120 s, then a burst of 7.4 s, then after 1, 10 and 30 s: 15.4 s in all.
# strength: a 1.6 MHz wide signal of 1 s at 0, +3, +6, +9.5 and 0 dB again: 5 s. After each it looks at the recording and stops if the level isn't what it
#   should be, if the signal spreads more beside its band than at 0 dB, and leaves out a step that would bring both receivers to their limit.
import json, os, signal, subprocess, sys, time
import numpy as np
WHAT, REPO, RXT, UB, OUT = sys.argv[1:6]; sys.path[:0] = [REPO + '/tools', REPO + '/evidence/2026-12-18-tx']
import sdr_tx as T, tx_null as N, bench as B
DBG = '/sys/kernel/debug/mt7921_sdr/'; dry = os.environ.get('DRY') == '1'; UB = UB.split(','); QG = 15729 / 16384; TOP = 7.5e6; STEPS = (0, 3, 6, 9.5, 0)
def say(*a): print(time.strftime('%T'), *a, flush=True)
class Rx:
    """both receivers for SECS at most; stopped in any case"""
    def __init__(s, name, secs): s.p = []; s.path = {b: f'{OUT}/{name}-{b}' for b in UB}; s.secs = secs
    def __enter__(s):
        t = time.time()
        try:
            for b in UB: s.p.append(subprocess.Popen([RXT, '--pid', '0xb812', '--bus', b, '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', os.environ.get('RXGAIN', '0'), '--seconds', str(s.secs), '--rec', s.path[b], '--rec-format', 'u64'], stdout=open(s.path[b] + '.log', 'w'), stderr=subprocess.STDOUT))
            for b in UB: s.wait(b, t)
        except BaseException: s.__exit__(); raise
        return s
    def __exit__(s, *_):
        for p in s.p:
            if p.poll() is None: p.send_signal(signal.SIGINT)
        for p in s.p:
            try: p.wait(8)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
    def wait(s, b, t):
        end = time.time() + 6
        while time.time() < end:
            try:
                r = N.Recording(s.path[b])
                if r.n and r.t[-1] > t: return r
            except (OSError, ValueError): pass
            time.sleep(.05)
        raise RuntimeError(f'receiver {b} does not run')
    def quiet(s, first=None):
        """why the channel isn't free, or None; and the line at the carrier, to compare with"""
        t = time.time(); r = s.wait(UB[0], t + .5); i, j = np.searchsorted(r.t, [t, t + .5]); why = N.busy(r, i, j, float(os.environ.get('RXGAIN', '0'))); l = N.line(r, i, j)
        return why or (f'a carrier is left, {l - first:.0f} dB over before' if first is not None and l > first + 6 else None), l
    def after(s, first):
        for _ in range(3):
            why, _l = s.quiet(first)
            if not why: return
        raise RuntimeError(f'5805 MHz is not quiet afterwards: {why}. If in doubt: tools/sdr-down.sh')
def send(x, rate, gain=0):
    if open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('tx_dry')
    t0 = time.time(); r = T.stream([x[k:k + 262144] for k in range(0, len(x), 262144)], rate, gain)
    if r['samples'] != len(x) // 4 or r['end'] != 1 or r['errno'] or r['cuts'] or r['gaps']: raise RuntimeError(f'not sent as it should be: {r}')
    return t0, time.time()
def signal16(secs):
    s = T.Shaper(T.ratio(2.5e6, 7530000)); x = B.wave(int(secs * 2.5e6 / 2 / B.N)) * 63.99; y = s(np.round(np.stack([x.real, x.imag], 1)).astype('<i2').tobytes(), last=True); assert not s.clipped; return y
def drift(R):
    cal = N.tone(5e6, N.STEP * np.array([0, 1, -1, 1j, -1j]), QG); long = signal16(7.4); t00 = time.time(); plan = [('idle', d) for d in (0, 10, 30, 60, 120)] + [('burst', 0)] + [('after the burst', d) for d in (1, 10, 30)]; ref = {'idle': t00}
    for n, (what, d) in enumerate(plan):
        if what == 'after the burst': ref.setdefault(what, end)
        if what != 'burst': time.sleep(max(0, ref[what] + (d / 10 if dry else d) - 3 - time.time()))        # the receiver takes about 3 s to start and to look
        with Rx(f'd{n}', 16) as rx:
            why, l = rx.quiet()
            if why: raise RuntimeError(f'nothing sent: {why}')
            t0, t1 = send(long, TOP) if what == 'burst' else send(cal, 5e6); end = t1; x = dict(what=what, t=t0 - t00)
            for b in UB if what != 'burst' and not dry else []:
                i, q, size = N.solve(N.measure(rx.wait(b, t1 + .1), t0, 5)); x[b] = i, q, size
            rx.after(l)
        R.append(x); say(f'{what}, {x["t"]:.0f} s:', *(f'receiver {b}: I {x[b][0]:+.2f}, Q {x[b][1]:+.2f} steps left ({x[b][2]:.2f} by the plain tone);' for b in UB if b in x))
        for b in UB: os.unlink(rx.path[b] + '.u64')
def look(r, t0, t1):
    """level of the band, spread 0.2 to 1.2 MHz beside it (below), highest sample, from the middle of a burst"""
    i, j = np.searchsorted(r.t, [t0, t1]); a = N.level(r, i, j, 2); on = i + 2 * np.flatnonzero(a > np.median(a[:4]) + 15)
    if len(on) * 2 < .8 * .9 * N.FS / N.NB: raise RuntimeError('burst not received')
    z = np.stack([r.z(k, k + 1) for k in range(on[0] + 200, on[-1] - 200, 3)]); w = np.hanning(N.NB); P = (abs(np.fft.fft((z - z.mean()) * w, axis=1)) ** 2).mean(0) / w.sum() ** 2; f = np.fft.fftfreq(N.NB, 1 / N.FS) - N.OFF; h = .7825e6
    return float(N.db(P[abs(f) < h].sum() / 1.5)), float(N.db(P[(f < -h - .2e6) & (f > -h - 1.2e6)].mean() / P[abs(f) < h * .8].mean())), float(max(abs(z.real).max(), abs(z.imag).max()))
def strength(R):
    x = signal16(1.0); base = {}; peak = {}; up = 0
    with Rx('s', 40) as rx:
        why, l = rx.quiet()
        if why: raise RuntimeError(f'nothing sent: {why}')
        for d in STEPS:
            if d > up and not dry and min(peak[b] * 10 ** ((d - up) / 20) for b in UB) > .8: say(f'{d:+g} dB left out: both receivers would be at their limit'); continue
            g, left = T.level(d); assert left == 0; t0, t1 = send(x, TOP, g); R.append(dict(name=f'2.5 MS/s brought to 7.5, {d:+g} dB', rate=7.5e6 + 2, d=1, t0=t0, t1=t1, db=d)); time.sleep(.2); ok = 0; bad = []
            for b in UB if not dry else []:
                p, s, top = look(rx.wait(b, t1 + .1), t0 - .1, t1 + .1); base.setdefault(b, (p, s)); full = top > .8; peak[b] = top; say(f'{d:+g} dB (GAIN {g}), receiver {b}: level {p:.1f} dBFS ({p - base[b][0]:+.1f}), beside the band {s:.1f} dB (at 0 dB {base[b][1]:.1f}), highest sample {top:.2f} of full scale'); R[-1][b] = p, s, top
                if full: continue
                ok += 1
                if abs(p - base[b][0] - d) > 1.5: bad.append(f'receiver {b}: level')
                if s > base[b][1] + 3: bad.append(f'receiver {b}: the signal spreads')
            rx.after(l)
            if dry: say(f'{d:+g} dB (GAIN {g}) dry'); continue
            if bad: raise RuntimeError('stopped, no stronger step: ' + '; '.join(bad))
            if not ok: raise RuntimeError('stopped, no stronger step: the receivers are at their limit')
            up = d
def main():
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry or open('/sys/module/mt7921e/parameters/sdr_tx_fast').read().strip() != 'Y': sys.exit('SDR_TX or SDR_TX_FAST is not as it should be')
    signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped')); os.makedirs(OUT); open(DBG + 'tx_dry', 'w').write('NY'[dry]); os.sched_setaffinity(0, T.quiet_cpus()); R = []; say('dry' if dry else 'ON AIR', WHAT); rc = 1
    try: dict(drift=drift, strength=strength)[WHAT](R); rc = 0
    except (RuntimeError, OSError) as e: say('STOPPED:', e)
    finally: json.dump(R, open(OUT + '/runs.json', 'w'))
    sys.exit(rc)
if __name__ == '__main__': main()
