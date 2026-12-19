# mt-wifi-sdr evidence (FINDINGS "Transmit stream"): the stream on air, recorded with both 8812BUs.
# TRANSMITS: 5805 MHz, chain 0, gain 0, about 80 s in all, the longest 60 s without a break (owner-approved 2026-12-19, once).
#   bench.py gen DATA.cs16 5                             5 s of numbered 2 ms frames (evidence/2026-12-18-tx/bench.py)
#   sudo python3 -I txair.py send RXTEST OUTDIR DATA.cs16   SDR mode up with SDR_TX=1; stops at the first thing that isn't as it should be
#   ENDS=1 in front of python3: only the ways a stream ends, about 18 s on air
#   REARM=1 in front of python3: without and with the timed re-arming, 20 s each, ABBA, and a made-up loss of the transmitter; about 82 s on air
#   PACE=1 in front of python3: messages to the card at 125 and 150 % of the play rate (debugfs dplay_pace) in turns, and 5.85 and 1 MS/s; about 55 s on air
#   SOAPY=1 in front of python3, with SOAPY_SDR_PLUGIN_PATH: through wifi-sdr's SoapySDR module and GNU Radio, about 22 s on air (with DRY=1 SDR_TX=1 is needed, else
#   the module has no TX channel; tx_dry keeps it off the air)
#   DRY=1 in front of python3, SDR mode up without SDR_TX: a rehearsal, nothing goes on air
#   python3 -I txair.py eval OUTDIR                      then bench.py eval OUTDIR for the signal quality
#   python3 -I txair.py sim                              the packet receiver against a made-up recording
import fcntl, importlib.util, json, os, random, re, signal, struct, subprocess, sys, threading, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); OLD = HERE + '/../2026-12-18-tx'; TOOL = HERE + '/../../tools/sdr_tx.py'
def load(n, p): s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
DT = [('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]; NB, FS, FR = 8192, 20e6, 10000; TF = FR * 6554 / 32768e6     # a frame lasts as long as the card's nearest rate makes it
s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800; db = lambda p: 10 * np.log10(np.maximum(p, 1e-12))
class Rec:
    def __init__(s, out): s.ix = np.fromfile(out + '/bus8.banks', DT); s.w = np.memmap(out + '/bus8.u64', '<u8', mode='r'); s.n = min(len(s.ix), len(s.w) // NB); s.t = s.ix['t'][:s.n]
    def z(s, i, j): x = np.asarray(s.w[i * NB:j * NB]); return (s12(x) + 1j * s12(x >> 12)).astype(np.complex64)
    def span(s, a, b): return np.searchsorted(s.t, [a, b])
def near(r, a, b, n=200):
    """power at 5805 MHz +-1.6 MHz, and of the strongest line within 60 kHz, dBFS"""
    i, j = r.span(a, b); win = np.hanning(NB); f = np.fft.fftfreq(NB, 1 / FS) - 5.02e6; P = 0; ks = range(i, j, max(1, (j - i) // n))
    for k in ks: z = r.z(k, k + 1); P = P + np.abs(np.fft.fft((z - z.mean()) * win)) ** 2
    P = P / max(1, len(ks)) / win.sum() ** 2 / 2048 ** 2; return float(db(P[np.abs(f) < 1.6e6].sum() / 1.5)), float(db(P[np.abs(f) < 60e3].max()))
def send():
    RXT, OUT, DATA = sys.argv[2:5]; T = load('t', TOOL); data = open(DATA, 'rb').read(); assert len(data) == 2500 * FR * 4
    dry = os.environ.get('DRY') == '1'                                       # rehearsal: SDR mode up WITHOUT SDR_TX, so nothing can go on air
    if dry and os.environ.get('SOAPY') != '1' and open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('rehearsal, but SDR_TX=1')
    if dry: open('/sys/kernel/debug/mt7921_sdr/tx_dry', 'w').write('Y')
    if open('/sys/kernel/debug/mt7921_sdr/tx_dry').read().strip() != 'NY'[dry]: sys.exit('tx_dry is not as it should be')
    procs = []; ok = set(); J = dict(steps=[], packets=[]); rc = 1
    def reader(n, p):
        for l in p.stdout:
            if '"streaming"' in l: ok.add(n)
    for n, ex in (('bus1', ['--bus', '1', '--port', '1', '--gapped']), ('bus8', ['--bus', '8', '--port', '1'])):
        p = subprocess.Popen([RXT, '--pid', '0xb812', *ex, '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', os.environ.get('SECS', '130'), '--rec', f'{OUT}/{n}', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        procs.append(p); threading.Thread(target=reader, args=(n, p), daemon=True).start()
    t = time.time()
    while len(ok) < 2 and time.time() < t + 15: time.sleep(.05)
    def say(*a): print(f'{time.strftime("%T")}', *a, flush=True)
    def quiet(name):
        """5805 MHz from 0.3 s after the end: back to what it was before the first transmission?"""
        t = time.time(); time.sleep(1.2); r = Rec(OUT); e = time.time() + 8
        while r.t[-1] < t + 1 and time.time() < e: time.sleep(.1); r = Rec(OUT)
        l = near(r, t + .3, t + 1); J['base'] = J.get('base') or l; good = r.t[-1] >= t + 1 and l[1] < J['base'][1] + 6
        J['steps'].append(dict(name='quiet after ' + name, t0=t + .3, t1=t + 1, level=l)); say(f'   {"quiet" if good else "NOT QUIET"} after {name}: {l[0]:.1f} dBFS, strongest line {l[1]:.1f}')
        if not good: raise RuntimeError('5805 MHz not quiet')
    def step(name, t0, t1, r, ends):
        J['steps'].append(dict(name=name, t0=t0, t1=t1, res=r)); say(f'{name}: {t1 - t0:.3f} s, {r}')
        if r is not None and (r['errno'] or r['end'] not in ends): raise RuntimeError('unexpected end')
        quiet(name)
    class Stream:                                                            # one stream by hand, to end it in different ways
        def __init__(s, rate=5000000): s.rate = rate; s.fd = os.open('/dev/mt7921_sdr', os.O_RDWR); fcntl.ioctl(s.fd, T.TUNE, struct.pack('<Q', 5805000000)); s.t0 = time.time(); fcntl.ioctl(s.fd, T.TX_START, struct.pack('<I', rate))
        def put(s, secs):
            n = int(secs * s.rate) * 4; k = 0
            while k < n: k += os.write(s.fd, memoryview(data)[k % len(data):][:min(262144, n - k)])
        def stop(s):
            a = bytearray(24); e = 0
            try: fcntl.ioctl(s.fd, T.TX_STOP, a, True)
            except OSError as x: e = x.errno
            s.t1 = time.time(); os.close(s.fd); return dict(zip(('samples', 'end', 'gaps', 'late', 'ring_low'), struct.unpack(T.RES, a)), errno=e)
    cpus = os.sched_getaffinity(0)
    def held():
        s = Stream(); s.put(1.5); tid = subprocess.run(['pgrep', '-x', 'sdr_tx'], capture_output=True, text=True).stdout.split()[0]; subprocess.run(['taskset', '-pc', '11', tid], capture_output=True)
        subprocess.run(['taskset', '-c', '11', 'chrt', '-f', '90', sys.executable, '-I', '-c', 'import time\nt=time.monotonic()+.04\nwhile time.monotonic()<t: pass']); t1 = time.time(); quiet('the card ended by itself, before TX_STOP'); r = s.stop(); step('feeder held up', s.t0, t1, r, (4,))
    def ends():                                                              # ENDS=1: only how a stream ends, about 18 s on air
        s = Stream(); s.put(1.5); r = s.stop(); step('ended by TX_STOP', s.t0, s.t1, r, (1,))
        for _ in range(3): held()
        s = Stream(); s.put(.5); time.sleep(11); t1 = time.time(); quiet('10 s without a write(), before TX_STOP'); r = s.stop(); step('nothing written', s.t0, t1, r, (6,))
    def rearm():                                                             # REARM=1
        dbg = '/sys/kernel/debug/mt7921_sdr/'
        if not dry:                                                          # a dry stream, nothing on air; tx_dry taken back makes the feeder see a transmitter that is off
            open(dbg + 'tx_dry', 'w').write('Y')
            try:
                if open(dbg + 'tx_dry').read().strip() != 'Y': raise RuntimeError('tx_dry')
                s = Stream(); s.put(.5)
            finally: open(dbg + 'tx_dry', 'w').write('N')
            t = time.time()
            try:
                while time.time() < t + 2: s.put(.1)
            except BrokenPipeError: pass
            t1 = time.time(); r = s.stop(); say(f'noticed within {(t1 - t) * 1e3:.0f} ms'); step('made-up loss, nothing on air', s.t0, t1, r, (7,))
        t0 = time.time(); r = T.burst(data[:1000 * FR * 4], 5e6); step('single burst, 2 s', t0, time.time(), r, (1,))
        for k, on in enumerate((0, 1, 1, 0)):
            if on and not dry: open(dbg + 'dplay_rearm', 'w').write('152')      # for one play
            s = Stream(); s.put(20); r = s.stop(); step(f'continuous {k}, {"re-armed every 1/8 s" if on else "not re-armed"}, 20 s', s.t0, s.t1, r, (1,))
            if r['gaps']: raise RuntimeError('gaps')
    def pace():                                                              # PACE=1
        knob = '/sys/kernel/debug/mt7921_sdr/dplay_pace'
        try:
            for k, (rate, pc, secs) in enumerate(((5000000, 125, 10), (5000000, 150, 10), (5000000, 150, 10), (5000000, 125, 10), (5850000, 125, 5), (5850000, 150, 5), (1000000, 150, 5))):
                open(knob, 'w').write(str(pc)); s = Stream(rate); s.put(secs); r = s.stop(); step(f'continuous {k} {rate / 1e6:g} MS/s {pc} %, {secs} s', s.t0, s.t1, r, (1,)); J['steps'][-2]['rate'] = rate
                if r['gaps']: raise RuntimeError('gaps')
        finally: open(knob, 'w').write('150')
    def soapy():                                                             # SOAPY=1
        import SoapySDR; from SoapySDR import SOAPY_SDR_TX as TX, SOAPY_SDR_CF32, SOAPY_SDR_END_BURST
        def kern(d): l = [l for l in subprocess.run(['dmesg'], capture_output=True, text=True).stdout.splitlines() if 'tx stream stopped' in l][-1]; return dict(zip(('end', 'samples', 'gaps', 'late', 'ring_low'), map(int, re.search(r'end (\d+)\): (\d+) samples, (\d+) gaps, (\d+) late, ring low (\d+)', l).groups())), errno=d)
        x = (np.frombuffer(data, '<i2') / 32767).astype(np.float32); x.tofile(OUT + '/data5.cf32')
        dev = SoapySDR.Device('driver=wsdr,pid=0x0616'); dev.setSampleRate(TX, 0, 5e6); dev.setFrequency(TX, 0, 5805e6); dev.setGain(TX, 0, 0); st = dev.setupStream(TX, SOAPY_SDR_CF32, [0])
        def put(a, n):
            k = 0
            while k < n:
                r = dev.writeStream(st, [x[2 * (a + k):2 * (a + n)]], n - k, SOAPY_SDR_END_BURST, timeoutUs=500000).ret
                if r <= 0: raise RuntimeError(f'writeStream {r}')
                k += r
        dev.activateStream(st); t0 = time.time(); put(0, 1000 * FR); d = dev.deactivateStream(st); step('single burst, 2 s', t0, time.time(), kern(d), (1,))
        rnd = random.Random(3); dev.activateStream(st); t0 = time.time()
        while time.time() < t0 + 5: m = rnd.randint(1, 13); a = rnd.randint(0, 2499 - m); J['packets'].append((a, m, time.time())); put(a * FR, m * FR); time.sleep(m * .002 + rnd.uniform(.012, .05))
        d = dev.deactivateStream(st); r = kern(d); step(f'{len(J["packets"])} packets in 5 s', t0, time.time(), r, (1,))
        if r['gaps'] != len(J['packets']) - 1: raise RuntimeError('gaps')
        dev.closeStream(st); del dev
        g = f'''import time
from gnuradio import gr, soapy, blocks
tb = gr.top_block(); s = blocks.file_source(gr.sizeof_gr_complex, "{OUT}/data5.cf32", True); h = blocks.head(gr.sizeof_gr_complex, 50000000)
k = soapy.sink("driver=wsdr,pid=0x0616", "fc32", 1, "", "", [""], [""]); k.set_sample_rate(0, 5e6); k.set_frequency(0, 5805e6); k.set_gain(0, 0); tb.connect(s, h, k)
a = time.time(); tb.run(); print("TIMES", a, time.time())'''
        p = subprocess.run([sys.executable, '-I', '-c', g], capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME='/tmp')); w = re.search(r'TIMES (\S+) (\S+)', p.stdout)
        if p.returncode or not w: raise RuntimeError('GNU Radio: ' + p.stderr[-300:])
        r = kern(0); step('continuous, GNU Radio, 10 s', float(w[1]), float(w[2]), r, (1,))
        if r['gaps'] or r['samples'] != 50000000: raise RuntimeError('gaps or samples missing')
        g = f'''import json, random, time, numpy as np, pmt
from gnuradio import gr, soapy, pdu
x = np.fromfile("{OUT}/data5.cf32", np.complex64); rnd = random.Random(4); P = []
tb = gr.top_block(); s = pdu.pdu_to_tagged_stream(gr.types.complex_t, "packet_len"); s.set_min_output_buffer(262144)
k = soapy.sink("driver=wsdr,pid=0x0616", "fc32", 1, "", "", [""], [""]); k.set_sample_rate(0, 5e6); k.set_frequency(0, 5805e6); k.set_gain(0, 0); tb.connect(s, k)
post = lambda p, m: s.to_basic_block()._post(pmt.intern(p), m); V = {{}}
a = time.time(); tb.start()
while time.time() < a + 5:
    m = rnd.randint(2, 13); i = rnd.randint(0, 2499 - m); v = pmt.init_c32vector(m * {FR}, x[i * {FR}:(i + m) * {FR}].tolist()); P.append((i, m, time.time())); post("pdus", pmt.cons(pmt.make_dict(), v)); time.sleep(m * .002 + rnd.uniform(.012, .05))
post("system", pmt.cons(pmt.intern("done"), pmt.from_long(1))); tb.wait(); print("TIMES", a, time.time(), json.dumps(P))'''
        p = subprocess.run([sys.executable, '-I', '-c', g], capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME='/tmp')); w = re.search(r'TIMES (\S+) (\S+) (.*)', p.stdout)
        if p.returncode or not w: raise RuntimeError('GNU Radio: ' + p.stderr[-300:])
        r = kern(0); P = json.loads(w[3]); step(f'{len(P)} packets, GNU Radio, 5 s', float(w[1]), float(w[2]), r, (1,)); J['steps'][-2]['packets'] = P
        n = sum(p[1] for p in P) * FR; say(f'   {r["gaps"]} gaps for {len(P)} packets, {r["samples"]} of {n} samples')
        if r['samples'] != n: raise RuntimeError('samples missing')
    try:
        if len(ok) < 2 or any(p.poll() is not None for p in procs): raise RuntimeError(f'receivers: only {ok}')
        time.sleep(1); quiet('nothing'); good = T.quiet_cpus(); os.sched_setaffinity(0, good); say('CPUs', good)
        for k, f in (('ENDS', ends), ('REARM', rearm), ('PACE', pace), ('SOAPY', soapy)):
            if os.environ.get(k) == '1': f(); sys.exit(0)
        if dry:                                                              # the single burst with and without that choice, in turns
            for k in range(24):
                os.sched_setaffinity(0, cpus if k % 2 else good); r = T.burst(data[:1000 * FR * 4], 5e6); say('any CPU ' if k % 2 else 'quiet CPU', r)
            os.sched_setaffinity(0, good)
        t0 = time.time(); r = T.burst(data[:1000 * FR * 4], 5e6); step('single burst, 2 s', t0, time.time(), r, (1,))
        rnd = random.Random(3); t0 = time.time(); s = Stream()
        while time.time() < t0 + 10:
            m = rnd.randint(1, 13); a = rnd.randint(0, 2499 - m); J['packets'].append((a, m, time.time())); os.write(s.fd, data[a * FR * 4:(a + m) * FR * 4]); time.sleep(m * .002 + rnd.uniform(.012, .05))
        r = s.stop(); step(f'{len(J["packets"])} packets in 10 s', t0, s.t1, r, (1,))
        if r['gaps'] != len(J['packets']) - 1: raise RuntimeError('gaps')
        s = Stream(); s.put(60); r = s.stop(); step('continuous, 60 s', s.t0, s.t1, r, (1,))
        if r['gaps']: raise RuntimeError('gaps')
        s = Stream(); s.put(1.5); r = s.stop(); step('ended by TX_STOP', s.t0, s.t1, r, (1,))
        s = Stream(); s.put(1.5); os.close(s.fd); step('ended by close()', s.t0, time.time(), None, ())
        p = subprocess.Popen([sys.executable, '-I', TOOL, '-', '5e6', '5'], stdin=open(DATA), stdout=subprocess.DEVNULL); t0 = time.time(); time.sleep(1.5); p.kill(); p.wait(); step('sender killed', t0, time.time(), None, ())
        held()
        rc = 0
    except (RuntimeError, OSError) as e: say('STOPPED:', repr(e))
    finally:
        for p in procs:
            if p.poll() is None: p.send_signal(signal.SIGINT)
        for p in procs: p.wait(timeout=90)
        json.dump(J, open(OUT + '/air.json', 'w'))
        q = [dict(name='bench single burst', t1=x['t1'], us=2e6, rate=5e6) for x in J['steps'] if x['name'].startswith('single')]
        for x in J['steps']:                                                 # 5 s at a time: the frame numbers repeat after that
            if x['name'].startswith('continuous'): n = int(x['name'].split()[-2]) // 5; q += [dict(name=f'bench {x["name"][:27]} {5 * k:2d}-{5 * k + 5} s', t1=x['t1'] - 5 * n - .02 + 5 * k + 5, us=5e6, rate=x.get('rate', 5e6)) for k in range(n)]
        json.dump(q, open(OUT + '/bursts.json', 'w'))
    sys.exit(rc)
def packets(z, f, B):
    """every frame in z (20 MS/s) by its preamble: [(time of symbol 0, number, bit errors)] and the carrier. f: carrier in z, Hz; it drifts by some kHz, so it is followed"""
    L = 4 * B.N; z = z - z.mean(); out = []
    for last in (0, 1):
        r4 = B.true(5e6) * 2 * (1 + (f - 5.0e6) / 5805e6); y = B.resample(z, FS, f, r4); c, _ = B.find(y, 0, r4); k = np.flatnonzero(c > .3); P = []
        while len(k): a = k[0]; p = a + int(np.argmax(c[a:a + 64])); k = k[k > p + 200]; P.append(p)
        if not P: return out, f
        if last: break
        h = [(lambda q: np.vdot(q[:512], q[512:]))(y[p:p + 1024] * np.conj(B.TPL[64:64 + 1024])) for p in P if p + 1024 <= len(y)]; f += np.angle(np.sum(h)) / 2 / np.pi / 512 * r4 if h else 0
    for p in P:
        if 24 <= p < len(y) - L - 24:
            x = B.demod(y, p)
            if x: out.append((p / r4, x['n'], int(x['bad'][np.concatenate(B.POS[:1])].sum())))
    return out, f
def collect(get, total, f, B, step=2000000, ov=600000):
    F = {}; fs = []
    for a in range(0, total, step):
        got, f = packets(get(a, min(total, a + step + ov)), f, B); fs += [f] if got else []
        for p, n, e in got: F[round((a / FS + p) / 1e-4)] = (a / FS + p, n, e)
    print(f'carrier from {min(fs) / 1e3 - 5000:+.1f} to {max(fs) / 1e3 - 5000:+.1f} kHz'); return [F[k] for k in sorted(F) if k - 1 not in F]
def check(F, P):
    """frames found against packets sent"""
    i = lost = torn = err = 0; gaps = []; end = None
    for a, m, *_ in P:
        got = []
        while i < len(F) and len(got) < m and F[i][1] == a + len(got): got.append(F[i]); i += 1
        lost += m - len(got)
        torn += sum(abs(y[0] - x[0] - TF) > 2e-6 for x, y in zip(got, got[1:])); err += sum(x[2] for x in got)
        if got and end: gaps.append(got[0][0] - end)
        end = got[-1][0] + TF if got else None
        while len(got) < m and i < len(F) and a <= F[i][1] < a + m: i += 1
    return f'{sum(p[1] for p in P)} frames in {len(P)} packets: {lost} not received, {torn} breaks inside a packet, {err} wrong QPSK bits, {len(F) - i} frames left over; silence between packets {min(gaps) * 1e3:.1f}-{max(gaps) * 1e3:.1f} ms'
def carrier(B, z): return max(np.arange(4.9e6, 5.14e6, 3e3), key=lambda f: B.find(B.resample(z, FS, f, 1e7), 0, 1e7)[0].max())
def ev():
    B = load('b', OLD + '/bench.py'); out = sys.argv[2]; r = Rec(out); J = json.load(open(out + '/air.json')); S = {x['name']: x for x in J['steps']}
    d = np.diff(r.ix['seq'][:r.n].astype(np.int64)); print(f'recording: {r.n * NB / FS:.1f} s, {np.sum(d != 1)} breaks, {np.sum(r.ix["fl"][:r.n] != 0)} flagged banks')
    for x in J['steps']:
        if 'level' in x: print(f"{x['name']}: {x['level'][0]:.1f} dBFS, strongest line {x['level'][1]:.1f}"); continue
        i, j = r.span(x['t0'] - .05, x['t1'] + .25); L = np.concatenate([(np.abs(r.z(k, min(j, k + 512))) ** 2).reshape(-1, 256).mean(1) for k in range(i, j, 512)]); L = db(L); on = np.median(L[L > np.percentile(L, 95) - 6]); g = L > on - 10; e = np.flatnonzero(np.diff(g.astype(int))); dt = 256 / FS
        if not len(e): print(x['name'], 'no signal seen'); continue
        off = [(a * dt, (b - a) * dt) for a, b in zip(e[1:-1:2], e[2:-1:2])]; D = np.array([a for a, b in off if b < 60e-6]); H = [(round(a - e[0] * dt, 3), round(b * 1e3, 3)) for a, b in off if b >= 60e-6]
        print(f"{x['name']}: level {on:.1f} dB, on for {(e[-1] - e[0]) * dt:.4f} s; {len(D)} short dips" + (f', every {np.median(np.diff(D)) * 1e3:.1f} ms' if len(D) > 2 else '') + ('' if 'packets' in x['name'] else f'; longer ones (s, ms): {H[:10]}')
              + (f"; end seen {x['t1'] - (r.t[i] + e[-1] * dt):+.3f} s before the program went on" if x.get('res') is None else ''))
    for x in [v for k, v in S.items() if 'packets' in k and 'level' not in v]:
        P = x.get('packets') or J['packets']
        i, j = r.span(x['t0'] - .02, x['t1'] + .02); w = next(v for k, v in S.items() if k.startswith('single')); a, b = r.span(w['t0'] + .5, w['t0'] + .52); f = carrier(B, r.z(a, b)); F = collect(lambda a, b: r.z(i + a // NB, i + -(-b // NB))[a % NB:][:b - a], (j - i) * NB, f, B)
        print(f'packets: carrier {f / 1e3 - 5000:+.0f} kHz, ' + check(F, P))
        k = np.array([p[0] for p in F]); n = [m for m in range(1, len(k)) if k[m] - k[m - 1] > .012]; t = r.t[i]; G = [near(r, t + k[m - 1] + .004, t + k[m] - .003, 8) for m in n[:60]]
        if G: print(f'in the gaps: {np.median([g[0] for g in G]):.1f} dBFS, strongest line {np.median([g[1] for g in G]):.1f}')
        s = np.array([p[2] for p in P]); h = np.cumsum([0] + [p[1] for p in P[:-1]]); u = len(h)      # the first frame of each packet, by counting
        if len(F) != sum(p[1] for p in P): print('frames missing: no delay'); continue
        print(f'from write() to the air: {np.percentile((t + k[h[:u]] - s[:u]) * 1e3, [0, 50, 100]).round(1)} ms (host clocks, +-1 ms)')
def sim():
    B = load('b', OLD + '/bench.py'); X = B.wave(60); rnd = random.Random(1); P = []; x = [np.zeros(30000, complex)]
    for _ in range(14): m = rnd.randint(1, 13); a = rnd.randint(0, 59 - m); P.append((a, m)); x += [X[a * FR:(a + m) * FR], np.zeros(rnd.randint(20000, 90000), complex)]
    for name, y in (('as sent', np.concatenate(x)), ('20 us lost in one', None)):
        if y is None: y = np.concatenate(x); k = int(np.flatnonzero(np.abs(y) > 0)[0]) + 5000 * 2 * P[0][1] - 10000 if P[0][1] > 1 else 60000; y = np.delete(y, slice(k, k + 100))
        z = B.simz(y, 5e6, FS, 25); g = lambda a, b: z[a:b]; f = carrier(B, z[:2000000]); print(f'sim, {name}: carrier {f / 1e3 - 5000:+.0f} kHz,', check(collect(g, len(z), f, B), P))
dict(send=send, eval=ev, sim=sim)[sys.argv[1]]()
