# mt-wifi-sdr evidence (FINDINGS "TX"): signal quality of 5 MS/s data against the tone power field.   sudo python3 -I txpower_data.py RXTEST OUTDIR QUARTER.cs16   then: bench.py eval OUTDIR
# TRANSMITS: 5805 MHz, owner-approved 2026-12-19: twelve 1 s bursts, samples at 1/4 of full scale, power 0 to 80. Needs a test build with debugfs tx_power and SDR_TX=1.
# Stops at the first error, when a level is 10 dB over the first burst, or near the recorder's limit.   python3 -I txpower_data.py eval OUTDIR: level and spectrum next to the signal
import importlib.util, json, os, signal, subprocess, sys, threading, time
import numpy as np
DT = [('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]; NB, FS = 8192, 20e6; s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800; F = np.fft.fftfreq(NB, 1 / FS) - 5.02e6; WIN = np.hanning(NB)
def spec(out, a, b, n=300):
    ix = np.fromfile(out + '/bus8.banks', DT); w = np.memmap(out + '/bus8.u64', '<u8', mode='r'); i, j = np.searchsorted(ix['t'], [a, b]); j = min(j, len(w) // NB); P = 0; pk = 0; ks = range(i, j, max(1, (j - i) // n))
    for k in ks: x = np.asarray(w[k * NB:(k + 1) * NB]); z = s12(x) + 1j * s12(x >> 12); pk = max(pk, np.abs(z.real).max(), np.abs(z.imag).max()); P = P + np.abs(np.fft.fft(z * WIN)) ** 2 / WIN.sum() ** 2 / 2048 ** 2 / 1.5
    return P / len(ks), int(pk)
db = lambda p: 10 * np.log10(max(p, 1e-12)); IN = np.abs(F) < 1.6e6; SH = (np.abs(F) > 2e6) & (np.abs(F) < 4.5e6)
if sys.argv[1] == 'eval':
    out = sys.argv[2]
    for c in json.load(open(out + '/bursts.json')):
        e = c['t1']; on, pk = spec(out, e - c['us'] / 1e6 + 0.05, e - 0.05); q, _ = spec(out, c['t0'] - 0.25, c['t0'] - 0.02)
        print(f"{c['name']}: level {db(on[IN].sum() - q[IN].sum()):.2f} dBFS, receiver noise in it {db(q[IN].sum()):.1f}; beside the signal (2-4.5 MHz off, noise taken off) {db(on[SH].sum() - q[SH].sum()) - db(on[IN].sum() - q[IN].sum()):+.1f} dB, with noise {db(on[SH].sum()):.1f}, noise alone {db(q[SH].sum()):.1f}; peak {pk}")
    sys.exit()
rxt, out, f = sys.argv[1:4]; R = os.environ.get('REPO', os.path.dirname(os.path.abspath(__file__)) + '/../..'); sp = importlib.util.spec_from_file_location('t', R + '/tools/sdr_tx.py'); T = importlib.util.module_from_spec(sp); sp.loader.exec_module(T)
data = open(f, 'rb').read(20000000); v = np.frombuffer(data, '<i2').astype(float); assert len(v) == 10000000 and np.hypot(v[::2], v[1::2]).max() <= 8192, 'not 1 s at a quarter of full scale'
PLAN = [0, 16, 32, 48, 64, 80, 80, 64, 48, 32, 16, 0]; assert len(PLAN) == 12 and max(PLAN) <= 80; H = '/sys/kernel/debug/mt7921_sdr/tx_power'; open(H, 'w').write('0')
p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', '60', '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok = threading.Event(); threading.Thread(target=lambda: [ok.set() for l in p.stdout if '"streaming"' in l], daemon=True).start(); done = []; rc = 0; ref = None
if not ok.wait(15): p.kill(); sys.exit('receiver not streaming')
time.sleep(0.5)
try:
    for k, pw in enumerate(PLAN):
        if p.poll() is not None: print('recording over'); rc = 1; break
        open(H, 'w').write(str(pw)); t0 = time.time(); r = T.burst(data, 5e6); t1 = time.time(); done.append(dict(name=f'bench {k} power {pw}', power=pw, rate=5e6, t0=t0, t1=t1, us=r['us'], log=str(r)))
        if r['errno'] or r['end'] != 1: print('stopped:', r); rc = 1; break
        end = time.time() + 6
        while np.fromfile(out + '/bus8.banks', DT)['t'][-1] < t1 + 0.05 and time.time() < end: time.sleep(0.05)
        P, pk = spec(out, t1 - 0.9, t1 - 0.1, 100); L = db(P[IN].sum()); ref = L if ref is None else ref; print(f'{k} power {pw}: {L:.2f} dBFS ({L - ref:+.2f}), peak {pk}; {r}', flush=True)
        if L > ref + 10 or L > -8 or pk > 1800: print('level limit: stopped'); rc = 1; break
        time.sleep(0.3)
finally:
    open(H, 'w').write('0')
    if p.poll() is None: p.send_signal(signal.SIGINT)
    p.wait(timeout=90); json.dump(done, open(out + '/bursts.json', 'w'))
sys.exit(rc)
