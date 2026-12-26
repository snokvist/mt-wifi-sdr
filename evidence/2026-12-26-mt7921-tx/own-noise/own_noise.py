# What does the 8812BU beside this PC's card hear at 5745 MHz while the card sends at 5825?   sudo [DRY=1] python3 -I own_noise.py OUTDIR      SDR mode up with SDR_TX=1 SDR_TX_FAST=1.
# TRANSMITS at 5825 MHz, lowest strength, .5 s a state, about 4 s in all, unless DRY=1; needs the owner's OK each time. Listens at 5741 MHz (20 MS/s, both antennas), so 5745 is off the receiver's own centre.
import json, os, signal, subprocess, sys, time
import numpy as np
H = os.path.expanduser('~/'); L = H + '.cache/mt-tx/modem/link/'; W = H + '.cache/mt-tx/mt7921air/tools'; OUT = sys.argv[1]; sys.path[:0] = [L, W]; import sdr_tx as T, tx_null as N, wifi_c as X
from fractions import Fraction
G = '/sys/kernel/debug/mt7921_sdr/tx_dry'; DRY = os.environ.get('DRY') == '1'; LISTEN = 5741; SECS = .5; NB = N.NB
if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == DRY: sys.exit('sdr_tx')
os.makedirs(OUT, exist_ok=True); signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped')); say = lambda *a: print(time.strftime('%T'), *a, flush=True)
def packets(r):
    h = np.load(L + 'taps-3-2.npy') if r == Fraction(3, 2) else T.Shaper(r).h; S = X.Sender(r.numerator, r.denominator, h); rng = np.random.default_rng(1); out = b''; k = 0; need = int(SECS * 5e6 * r) * 4
    while len(out) < need: out += S.packet(rng.bytes(1500), k, 1 + k % 127, 'qam34', 0., 0, 500); k += 1
    return out[:need]
A, B = Fraction(3, 2), Fraction(256, 185)          # 7.5 MS/s, copies 80 MHz below at -2.5 and +5 MHz from 5745; 6.919 (18.5 cycles a sample), copies at -3.9 and +3.0
SIL = bytes(int(SECS * 7.5e6) * 4); STATES = [('card idle', None, None, None), ('bus at 320 MHz, transmitter off', 'Y', SIL, A), ('sending silence', 'N', SIL, A), ('packets, 7.5 MS/s', 'N', packets(A), A), ('packets, 6.92 MS/s', 'N', packets(B), B), ('card idle again', None, None, None)]
res = []; rc = 1
try:
    for gain in (20, 40):
        [os.unlink('/dev/shm/own' + e) for e in ('.u64', '.banks', '.json') if os.path.exists('/dev/shm/own' + e)]
        p = subprocess.Popen([H + 'dev/wifi-sdr/build/wsdr_rxtest', '--pid', '0xb812', '--bus', '2', '--port', '1', '--freq', str(LISTEN * 1000000), '--rate', '2', '--gain', str(gain), '--seconds', '12', '--rec', '/dev/shm/own', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            e = time.time() + 8
            while time.time() < e:
                try:
                    if N.Recording('/dev/shm/own').n > 300: break
                except (OSError, ValueError): pass
                time.sleep(.05)
            else: raise RuntimeError('the receiver does not run')
            T_ = []
            for name, dry, data, r in STATES:
                if data is None: t0 = time.time(); time.sleep(SECS); t1 = time.time()
                else:
                    open(G, 'w').write('Y' if DRY else dry); 
                    if open(G).read().strip() != ('Y' if DRY else dry): raise RuntimeError('tx_dry')
                    t0 = time.time(); q = T.stream([data], int(5e6 * r), 0, mhz=5825); t1 = time.time()
                    if q['end'] != 1 or q['errno'] or q['late']: raise RuntimeError(f'{name}: {q}')
                T_.append((name, t0 + .06, t1 - .06)); time.sleep(.15)
            time.sleep(.3)
        finally: open(G, 'w').write('Y'); p.send_signal(signal.SIGINT); p.wait(8)
        R = N.Recording('/dev/shm/own'); n = 1024; w = np.hanning(n); f = np.fft.fftshift(np.fft.fftfreq(n, 1 / N.FS)) / 1e6 + LISTEN; part = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
        for name, a, b in T_:
            i, j = np.searchsorted(R.t, [a, b]); P = [[], []]; top = [0, 0]
            for k in range(i, j - 1, max(1, (j - i) // 300)):
                x = np.asarray(R.w[k * NB:(k + 1) * NB])
                for c in (0, 1):
                    z = (part(x >> 24 * c) + 1j * part(x >> (24 * c + 12))) / 2048.; top[c] = max(top[c], abs(z.real).max(), abs(z.imag).max()); P[c].append((abs(np.fft.fft(z.reshape(-1, n) * w, axis=1)) ** 2).mean(0) / n / (w ** 2).sum())
            P = np.fft.fftshift(np.array(P), axes=2); res.append((gain, name, P)); M = np.median(P, 1); inb = abs(f - 5745) < 2.1
            print(f'gain {gain}, {name}: at 5745 +-2.1 MHz ' + ', '.join(f'antenna {"AB"[c]} {10 * np.log10(M[c][inb].sum()):.1f} dBFS (mean {10 * np.log10(P[c].mean(0)[inb].sum()):.1f}, highest sample {top[c]:.2f})' for c in (0, 1)), flush=True)
    rc = 0
except (RuntimeError, OSError, subprocess.TimeoutExpired) as e: say('STOPPED', repr(e))
finally:
    open(G, 'w').write('Y'); [os.unlink('/dev/shm/own' + e) for e in ('.u64', '.banks', '.json') if os.path.exists('/dev/shm/own' + e)]
    if res: np.savez(OUT + '/own.npz', f=f, names=[f'{g} {n}' for g, n, _ in res], med=np.array([np.median(P, 1) for *_, P in res]), mean=np.array([P.mean(1) for *_, P in res]))
sys.exit(rc)
