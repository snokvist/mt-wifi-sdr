# The analog transmit gain of this PC's card: 0x83007250 / 0x83017250 [27] manual, [26:20] index (MT7996's "manual TX gain" in t0x0/w1700k, phy_cal.h; not known for the MT7922).
#   sudo [DRY=1] python3 -I again.py OUTDIR      SDR mode up with SDR_TX=1 SDR_TX_FAST=1.  TRANSMITS at 5825 MHz, at most today's level: per index .25 s of a tone at +1 MHz and .25 s of silence.
# Upwards from a low index; stops when the tone is as strong as without the manual gain. Then the same indexes with the receiver at 5745 MHz (noise). Each stream: registers written before, put back after.
import json, os, signal, struct, subprocess, sys, time
import numpy as np
H = os.path.expanduser('~/'); W = H + '.cache/mt-tx/mt7921air/tools'; OUT = sys.argv[1]; sys.path[:0] = [W]; import sdr_tx as T, tx_null as N
D = '/sys/kernel/debug/mt7921_sdr/'; DRY = os.environ.get('DRY') == '1'; NB = N.NB; REG = (0x83007250, 0x83017250); MASK = 0x0ff00000; IDX = [int(x) for x in os.environ.get('IDX', '4 12 20 28 36 40 44 48 52 56 60 62').split()]; CH = [int(c) for c in os.environ.get('CH', '0 1').split()]
if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == DRY or open('/sys/module/mt7921e/parameters/sdr_tx_fast').read().strip() != 'Y': sys.exit('SDR mode is not as it should be')
os.makedirs(OUT, exist_ok=True); open(D + 'tx_dry', 'w').write('NY'[DRY]); signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped')); say = lambda *a: print(*a, flush=True); db = lambda x: 10 * np.log10(max(x, 1e-15))
def phy(a, clr=0, st=0):
    with open(D + 'phy', 'w') as f: f.write(f'{a:x} {clr:x} {st:x}')
    return int(open(D + 'phy').read().split()[1], 16)
def rf(p, r):
    with open(D + 'rf', 'w') as f: f.write(f'{p:x} {r:x}')
    return int(open(D + 'rf').read().split()[1], 16)
R = 7.5e6; n = int(.25 * R); t = np.arange(n) / R; x = .3 * 32767 * np.exp(2e6j * np.pi * t); x = np.r_[x, np.zeros(n)]; X = np.round(np.stack([x.real, x.imag], 1)).astype('<i2').tobytes(); part = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
class Rx:
    def __init__(s, mhz, g):
        s.clean(); s.mhz = mhz; s.p = subprocess.Popen([H + 'dev/wifi-sdr/build/wsdr_rxtest', '--pid', '0xb812', '--bus', '2', '--port', '1', '--freq', str(mhz * 1000000), '--rate', '2', '--gain', str(g), '--seconds', '40', '--rec', '/dev/shm/again', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        s.upto(0, 300)
    def upto(s, t, n=0):
        e = time.time() + 8
        while time.time() < e:
            try:
                r = N.Recording('/dev/shm/again')
                if r.n > n and r.t[-1] > t: return r
            except (OSError, ValueError): pass
            time.sleep(.03)
        raise RuntimeError('the receiver does not run')
    def clean(s): [os.unlink('/dev/shm/again' + e) for e in ('.u64', '.banks', '.json') if os.path.exists('/dev/shm/again' + e)]
    def stop(s): s.p.send_signal(signal.SIGINT); s.p.wait(8); s.clean()
    def psd(s, a, b, nf=1024):
        """per antenna, median over the blocks; and the highest sample"""
        r = s.upto(b + .02); i, j = np.searchsorted(r.t, [a, b]); w = np.hanning(nf); P = [[], []]; top = 0
        for k in range(i, j - 1, max(1, (j - i) // 80)):
            y = np.asarray(r.w[k * NB:(k + 1) * NB])
            for c in (0, 1): z = (part(y >> 24 * c) + 1j * part(y >> (24 * c + 12))) / 2048.; top = max(top, abs(z.real).max(), abs(z.imag).max()); P[c].append((abs(np.fft.fft(z.reshape(-1, nf) * w, axis=1)) ** 2).mean(0) / nf / (w ** 2).sum())
        return np.fft.fftfreq(nf, 1 / N.FS) / 1e6 + s.mhz, np.median(np.array(P), 1), top
def send(idx):
    """one stream with the manual gain IDX (None: as always)"""
    was = [phy(a) for a in REG]
    try:
        if idx is not None:
            for c in CH:
                phy(REG[c], MASK, 1 << 27 | idx << 20)
                if (phy(REG[c]) ^ was[c] & ~MASK) != 1 << 27 | idx << 20: raise RuntimeError(f'{REG[c]:08x} does not take {idx}: {phy(REG[c]):08x}')
        look = {}
        q = T.stream([X], int(R), 0, mhz=5825); t1 = time.time()
    finally:
        for a, v in zip(REG, was):
            if phy(a, 0xffffffff, v) != v: raise RuntimeError(f'{a:08x} not put back')
    if q['end'] != 1 or q['errno'] or q['late']: raise RuntimeError(f'not sent as it should be: {q}')
    return t1, look, was, [phy(a) for a in REG]
res = []; rc = 1
try:
    use = []
    for mhz, gain in ((5820, 0), (5741, 20)):
        rx = Rx(mhz, gain); ref = None
        try:
            for idx in [None] + (IDX if mhz == 5820 else use) + [None]:
                q0 = time.time(); time.sleep(.12); t1, look, was, now = send(idx); e = t1 - .012          # the stream's end: the last sample some ms before TX_STOP returns
                f, off, _ = rx.psd(q0, q0 + .1); f, tone, top = rx.psd(e - .42, e - .30); f, sil, _ = rx.psd(e - .2, e - .04); time.sleep(.05)
                b = (abs(f - 5826) < .3) if mhz == 5820 else abs(f - 5745) < 2.1; car = abs(f - 5825) < .06; v = [[db(P[c][b].sum()) for c in (0, 1)] for P in (off, tone, sil)]; o = dict(mhz=mhz, idx=idx, off=v[0], tone=v[1], sil=v[2], top=float(top), look=look, was=was, now=now, carrier=[db(sil[c][car].sum()) for c in (0, 1)]); res.append(o)
                say(f'{mhz} MHz, index {"as always" if idx is None else idx}: ' + ('tone' if mhz == 5820 else 'noise with a tone') + f' {v[1][0]:.1f} / {v[1][1]:.1f} dBFS, silence {v[2][0]:.1f} / {v[2][1]:.1f}, transmitter off {v[0][0]:.1f} / {v[0][1]:.1f}; highest sample {top:.2f}' + (f'; carrier {o["carrier"][0]:.1f} / {o["carrier"][1]:.1f}' if mhz == 5820 else ''))
                if mhz == 5820:
                    m = db(sum(10 ** (q / 10) for q in v[1]))
                    if idx is None and ref is None: ref = m; say('   registers as found:', [f'{w:08x}' for w in was], look)
                    elif idx is not None:
                        if not DRY and m > ref + .5: say('   as strong as always or more: no higher index'); break
                        use.append(idx)
        finally: rx.stop()
    rc = 0
except (RuntimeError, OSError, subprocess.TimeoutExpired) as e: say('STOPPED', repr(e))
finally: open(D + 'tx_dry', 'w').write('Y'); json.dump(res, open(OUT + '/again.json', 'w'))
sys.exit(rc)
