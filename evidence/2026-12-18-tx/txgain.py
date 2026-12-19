# mt-wifi-sdr evidence (FINDINGS "TX"): the transmit gain as shipped (MT7921_SDR_TX_GAIN, Receiver::send, SoapySDR).   sudo SOAPY_SDR_PLUGIN_PATH=... python3 -I txgain.py RXTEST OUTDIR QUARTER.cs16   then: bench.py eval OUTDIR
# TRANSMITS: 5805 MHz, owner-approved 2026-12-19: six 1 s bursts, two each at 0, 5 and 9.5 dB, samples at 1/4 of full scale. Needs SDR_TX=1.
# Driver tool: no gain asked for, 9.5 dB, no gain asked for (so the gain must go back to 0 at open); then SoapySDR: 5, 9.5, 5 dB. Every burst's level is checked.
# Stops at the first error, when a level is 10.5 dB over the first burst, or near the recorder's limit.   python3 -I txgain.py eval OUTDIR: level and spectrum next to the signal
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
import errno, fcntl, struct
import SoapySDR
from SoapySDR import SOAPY_SDR_CS16, SOAPY_SDR_END_BURST, SOAPY_SDR_TX
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); no = 0                  # refused without sending anything
for g, want in ((80, 0), (81, errno.EINVAL), (0xffffffff, errno.EINVAL)):
    try: fcntl.ioctl(fd, 0x40045309, struct.pack('<I', g)); e = 0
    except OSError as x: e = x.errno
    no += e != want; print(f'TX_GAIN {g}: {"ok" if e == want else "WRONG"} ({errno.errorcode.get(e, 0)})')
os.close(fd)                                                        # (80 was set here: the first burst must still be at 0)
if no: sys.exit('gain limits wrong: nothing sent')
PLAN = [('tool', 0, 0), ('tool', 80, 9.5), ('tool', 0, 0), ('soapy', 5, 5), ('soapy', 9.5, 9.5), ('soapy', 5, 5)]; assert len(PLAN) == 6
p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', '60', '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok = threading.Event(); threading.Thread(target=lambda: [ok.set() for l in p.stdout if '"streaming"' in l], daemon=True).start(); done = []; rc = 0; ref = None
if not ok.wait(15): p.kill(); sys.exit('receiver not streaming')
time.sleep(0.5); dev = st = None
def soapy(g):
    global dev, st
    if dev is None:
        dev = SoapySDR.Device('driver=wsdr,pid=0x0616'); q = dev.getGainRange(SOAPY_SDR_TX, 0); print('soapy gains', dev.listGains(SOAPY_SDR_TX, 0), 'range', q.minimum(), q.maximum(), 'at start', dev.getGain(SOAPY_SDR_TX, 0)); assert dev.getGain(SOAPY_SDR_TX, 0) == 0 and abs(q.maximum() - 9.5) < 1e-9
        for v, want in ((50, 9.5), (-3, 0)): dev.setGain(SOAPY_SDR_TX, 0, v); assert abs(dev.getGain(SOAPY_SDR_TX, 0) - want) < 1e-9
        dev.setSampleRate(SOAPY_SDR_TX, 0, 5e6); dev.setFrequency(SOAPY_SDR_TX, 0, 5805e6); st = dev.setupStream(SOAPY_SDR_TX, SOAPY_SDR_CS16, [0]); dev.activateStream(st)
    dev.setGain(SOAPY_SDR_TX, 0, 'TX', g); x = np.frombuffer(data, '<i2'); a = dev.writeStream(st, [x], len(x) // 2, SOAPY_SDR_END_BURST).ret; b = dev.readStreamStatus(st, timeoutUs=0); return dict(us=1000065, nominal_us=True, end=1 if a == len(x) // 2 and b.ret == 0 else -1, errno=0, ret=a, status=b.ret)
try:
    for k, (how, g, want) in enumerate(PLAN):
        if p.poll() is not None: print('recording over'); rc = 1; break
        t0 = time.time(); r = soapy(g) if how == 'soapy' else T.burst(data, 5e6, g); t1 = time.time(); done.append(dict(name=f'bench {k} {how} {want} dB', gain=want, rate=5e6, t0=t0, t1=t1, us=r['us'], log=str(r)))
        if r['errno'] or r['end'] != 1: print('stopped:', r); rc = 1; break
        end = time.time() + 6
        while np.fromfile(out + '/bus8.banks', DT)['t'][-1] < t1 + 0.05 and time.time() < end: time.sleep(0.05)
        P, pk = spec(out, t1 - 0.9, t1 - 0.1, 100); L = db(P[IN].sum()); ref = L if ref is None else ref; off = abs(L - ref - want) > 1; print(f'{k} {how} {want} dB: {L:.2f} dBFS ({L - ref:+.2f}{", NOT as asked" if off else ""}), peak {pk}; {r}', flush=True)
        if off or k == 0 and L > -26.5: print('not the level asked for: stopped'); rc = 1; break        # (-31.3 dBFS at gain 0 in s24, same place and settings)
        if L > ref + 10.5 or L > -8 or pk > 1800: print('level limit: stopped'); rc = 1; break
        time.sleep(0.3)
finally:
    if p.poll() is None: p.send_signal(signal.SIGINT)
    p.wait(timeout=90); json.dump(done, open(out + '/bursts.json', 'w'))
sys.exit(rc)
