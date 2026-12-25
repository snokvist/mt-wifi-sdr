# On air: the sleeping feeder against the old one, the highest rate, and levels from 0 to -30 dB. 5805 MHz, chain 0. TRANSMITS RUNS, 1.9 s each; needs the
# owner's OK each time. STRONG=1: +3, +6 and +9.5 dB too, stronger than anything sent before 2026-12-25 (TX_GAIN was tested with samples up to 128 DAC steps, these have 385): only with
# an OK that names them. SDR mode up with SDR_TX=1 SDR_TX_FAST=1, tools/tx_null.py run before. Nothing is sent if somebody else is on the channel.
#   sudo [DRY=1] python3 -I air.py REPO RXTEST BUS,BUS OUTDIR      two RTL8812BUs at 5800 MHz, the first at 0 dB gain, the second at 20 (DRY=1: SDR mode without SDR_TX)
#   then python3 -I ../2026-12-25-bus-clock/air.py eval REPO OUTDIR, and bleed.py there
import json, os, signal, struct, subprocess, sys, threading, time
import numpy as np
REPO, RXT, UB, OUT = sys.argv[1:5]; sys.path[:0] = [REPO + '/tools', REPO + '/evidence/2026-12-18-tx']
import sdr_tx as T, tx_null as N, bench as B
DBG = '/sys/kernel/debug/mt7921_sdr/'; dry = os.environ.get('DRY') == '1'; UB = UB.split(',')
# name, messages a group (0: the old feeder), the rate of the signal itself, the code for it in the evaluation, level in dB
FULL, N31, N16 = 7.5e6, 7.5e6 + 1, 7.5e6 + 2; BASE = {FULL: 7.5e6, N31: 5e6, N16: 2.5e6, 5e6: 5e6}
RUNS = [('7.5 MS/s, old feeder', 0, FULL, 0), ('7.5 MS/s, sleeping feeder', 60, FULL, 0), ('7.5 MS/s, old feeder, again', 0, FULL, 0), ('7.5 MS/s, sleeping feeder, again', 60, FULL, 0),
        ('5 MS/s, old feeder', 0, 5e6, 0), ('5 MS/s, sleeping feeder', 60, 5e6, 0), ('5 MS/s brought to 7.5', 60, N31, 0)] + [(f'2.5 MS/s brought to 7.5, {d:+g} dB', 60, N16, d) for d in (0, -10, -20, -30) + ((3, 6, 9.5) if os.environ.get('STRONG') == '1' else ())]
if os.environ.get('FEEDER') == '1': RUNS = RUNS[:4]      # only the two feeders in turns, 7.6 s
put = lambda n, v: open(DBG + n, 'w').write(str(v)); say = lambda *a: print(time.strftime('%T'), *a, flush=True)
def wave(code, d):
    base = BASE[code]; t = np.arange(int(.5 * base)) / base; x = np.concatenate([.3 * 32767 * np.exp(2e6j * np.pi * t), B.wave(int(1.4 * base / 2 / B.N)) * 63.99]); assert max(abs(x.real).max(), abs(x.imag).max()) < 30000
    r = T.Fraction(1) if code in (FULL, 5e6) else T.ratio(base, 7530000); g, left = T.level(d); s = T.Shaper(r, left); y = s(np.round(np.stack([x.real, x.imag], 1)).astype('<i2').tobytes(), last=True); assert not s.clipped and base * r == (5e6 if code == 5e6 else 7.5e6); return y, g
def main():
    if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == dry or open('/sys/module/mt7921e/parameters/sdr_tx_fast').read().strip() != 'Y': sys.exit('SDR_TX or SDR_TX_FAST is not as it should be')
    X = [wave(c, d) for _, _, c, d in RUNS]; os.makedirs(OUT); P = []; R = []; rc = 1; put('tx_dry', 'NY'[dry]); say('dry' if dry else 'ON AIR')
    def rec(b):
        end = time.time() + 5
        while time.time() < end:
            try:
                r = N.Recording(f'{OUT}/rx{b}')
                if r.n and r.t[-1] > start: return r
            except (OSError, ValueError): pass
            time.sleep(.05)
        raise RuntimeError(f'receiver {b} does not run')
    first = []
    def level():
        nonlocal start; start = time.time() + .4; r = rec(UB[0]); i, j = np.searchsorted(r.t, [start - .4, start]); l = N.line(r, i, j); first.append(l); return N.busy(r, i, j) or (f'a carrier is left, {l - first[0]:.0f} dB over before' if l > first[0] + 6 else None)
    start = time.time(); signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped'))
    try:
        for b, g in zip(UB, ('0', '20')): P.append(subprocess.Popen([RXT, '--pid', '0xb812', '--bus', b, '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', g, '--seconds', '75', '--rec', f'{OUT}/rx{b}', '--rec-format', 'u64'], stdout=open(f'{OUT}/rx{b}.log', 'w'), stderr=subprocess.STDOUT))
        for b in UB: rec(b)
        os.sched_setaffinity(0, T.quiet_cpus()); why = level() or level(); say('before:', why or 'quiet')
        if why: raise RuntimeError('nothing sent')
        for (name, group, code, d), (x, g) in zip(RUNS, X):
            put('dplay_batch', group)
            if open(DBG + 'tx_dry').read().strip() != 'NY'[dry]: raise RuntimeError('tx_dry')
            t0 = time.time(); r = T.stream([x[k:k + 262144] for k in range(0, len(x), 262144)], 5e6 if code == 5e6 else 7.5e6, g); R.append(dict(name=name, rate=code, d=1, t0=t0, t1=time.time(), res=r)); time.sleep(.3)
            why = level() and level() and level(); say(f'{name}, GAIN {g}: {r}; afterwards', why or 'quiet')
            if why: raise RuntimeError('5805 MHz is not quiet')
            if r['samples'] != len(x) // 4 or r['end'] != 1 or r['errno'] or r['cuts'] or r['gaps']: raise RuntimeError('not as it should be')
        rc = 0
    except Exception as e: say('STOPPED:', repr(e))
    finally:
        for p in P:
            if p.poll() is None: p.send_signal(signal.SIGINT)
        for p in P:
            try: p.wait(10)
            except subprocess.TimeoutExpired: p.kill()
        try: put('dplay_batch', 60)
        except OSError as e: say(e)
        json.dump(R, open(OUT + '/runs.json', 'w'))
    sys.exit(rc)
if __name__ == '__main__': main()
