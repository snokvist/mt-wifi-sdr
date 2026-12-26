# link8.py: as link6.py, with long packets and 16-QAM 3/4 both ways.
# As link5.py in three parts: the Radxa sends alone while this PC's 8812BU records it (level), then alone while it decodes (ALONE s), then both (SECS s).
# Both directions at once: this PC sends at 5825 MHz (MT7922, fast.py) and the Radxa at 5745 (MT7921, far5.py); each hears the other with its RTL8812BU
# and gets its own frequency error back inside the other's packets. ssh only starts, stops and logs.
#   sudo [DRY=1] SECS=30 python3 -I link5.py OUTDIR      SDR modes up on both. TRANSMITS on both unless DRY=1; needs the owner's OK each time
# DRY: neither card is on air; the packets go through ssh with a made-up drift instead.
import json, os, re, shutil, signal, socket, struct, tempfile, subprocess, sys, threading, time
import numpy as np
H = os.path.expanduser('~/'); M = H + '.cache/mt-tx/modem/link/'; OUT = sys.argv[1]; DRY = os.environ.get('DRY') == '1'; SECS = int(os.environ['SECS']); ALONE = int(os.environ.get('ALONE', '10')); RXT = H + 'dev/wifi-sdr/build/wsdr_rxtest'; A, B = 5825, 5745; G = '/sys/kernel/debug/mt7921_sdr/tx_dry'
SSH = ['sudo', '-u', 'USER', 'ssh'] + open(H + '.cache/mt-tx/radxa/sshopts').read().split() + ['USER@RADXA']; sys.path[:0] = [M, H + '.cache/mt-tx/isolation/tools']; import follow, sdr_tx as T, tx_null as N
if (open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N') == DRY or open('/sys/module/mt7921e/parameters/sdr_tx_fast').read().strip() != 'Y': sys.exit('SDR mode is not as it should be')
open(G, 'w').write('NY'[DRY]); signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped')); say = lambda *a: print(time.strftime('%T'), *a, flush=True)
gnu = dict(os.environ, FASTLOG=OUT + '/fast.json', MCS=os.environ.get('MCS', 'qam34'))
env = dict(os.environ, DEVOURER_PID='0xb812', DEVOURER_USB_BUS='2', DEVOURER_USB_PORT='1', DEVOURER_CHANNEL=str((B - 5000) // 5), DEVOURER_NB_BW='5', DEVOURER_STREAM_OUT='1', DEVOURER_RX_KEEP_CORRUPTED='1', DEVOURER_RX_DUMP_ALL='1')
P = []; ready = {}; U = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); L = follow.Listener(); K = threading.Lock(); PONG = []; REP = []; OWN = []; HEARD = []; BAD = []; shift = [None]; t00 = time.monotonic(); last = [b'']
def heard(body, cfo, t, evm=None):
    """a good packet of the Radxa: its frequency for our report, and its report of ours for the sender"""
    HEARD.append(t)
    with K: L.packet(cfo, evm)
    if body[4:8] == b'FREQ' and (r := body[8:100].rstrip(b' \0')) and r != last[0]: last[0] = r; REP.append((t, json.loads(r))); U.sendto(r, ('127.0.0.1', 5201))          # (4 bytes of FCS follow)
fake = lambda t, s: -40 + .5 * min(t, 60) + s          # DRY: kHz
def tail(n, p, word, f):
    for l in p.stdout:
        t = time.monotonic(); f.write(f'{t:.6f} {l}')
        if n == 'far' and l.startswith('pong '): PONG.append((float(l.split()[1]), t, float(l.split()[2])))
        if n == 'far' and l.startswith('air ') and DRY: w = l.split(); heard(bytes.fromhex(w[1]) + b'\xde\xad\xbe\xef', max(-128, min(127, round(fake(t - t00, float(w[2])) / follow.UNIT))), t, -29 if t - t00 < 9 else -39)          # (poor at first: the Radxa has to start again)
        if n == 'chip' and l.startswith('{"ev":"rx.frame"') and '"crc":0' in l:
            try: e = json.loads(l); e['sa'] == follow.SA and heard(bytes.fromhex(e['body']), e['cfo'], t, e['evm'][0])
            except (ValueError, KeyError) as x: BAD.append(repr(x))          # never stop reading
        if n == 'gnu' and l.startswith('shift '): shift[0] = float(l.split()[3])
        if word in l: ready.setdefault(n, t)
    f.close()
def start(n, cmd, word, **k): p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **k); P.append(p); p.name = n; p.th = threading.Thread(target=tail, args=(n, p, word, open(f'{OUT}/{n}.log', 'w')), daemon=True); p.th.start(); return p
def wait(n, sec):
    e = time.monotonic() + sec
    while n not in ready:
        if time.monotonic() > e or any(p.poll() is not None for p in P): raise RuntimeError(f'{n} is not ready')
        time.sleep(.02)
def end(p):
    if p.stdin: p.stdin.close()
    elif p.poll() is None: p.send_signal(signal.SIGTERM)
    try: p.wait(25 if p.stdin else 6)
    except subprocess.TimeoutExpired: p.kill(); p.wait()
    p.th.join(3); P.remove(p)
def tell(s): far.stdin.write(s + '\n'); far.stdin.flush()
def ping(k):
    for _ in range(k): tell(f'ping {time.monotonic():.6f}'); time.sleep(.03)
def own(stop):
    """our report of the Radxa's frequency, as one more packet of ours; DRY: what the Radxa would hear of us, ten packets a second"""
    k = 0
    while not stop.wait(.05):
        now = time.monotonic()
        with K: r = L.report(now)
        if r: b = struct.pack('<I', 0xf0000000 + len(OWN)) + b'FREQ' + r.ljust(92); OWN.append((now, json.loads(r))); U.sendto(b, ('127.0.0.1', 5200))
        if DRY and shift[0] is not None and (r or k % 2 == 0): tell(f'air {(b if r else bytes(100)).hex()}deadbeef {max(-128, min(127, round(fake(now - t00, shift[0]) / follow.UNIT)))}')
        k += 1
def kern(t0): return [tuple(map(int, m)) for m in re.findall(r'tx stream stopped \(end (\d+)\): (\d+) samples, (\d+) gaps, (\d+) late, ring low (\d+)', subprocess.run(['journalctl', '-k', '--since', f'@{t0:.3f}', '-o', 'cat'], capture_output=True, text=True).stdout)]
def level(gain):
    """the Radxa's packets here: peak level in 5 MHz against what is there between them, dB"""
    d = tempfile.mkdtemp(prefix='link6-', dir='/dev/shm')
    try:
        subprocess.run([RXT, '--pid', '0xb812', '--bus', '2', '--port', '1', '--freq', str((B - 5) * 1000000), '--rate', '2', '--gain', str(gain), '--seconds', '1.5', '--rec', d + '/r', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        r = N.Recording(d + '/r'); z = r.z(10, min(r.n - 1, 2900)).ravel(); n = 2000; z = z[:len(z) // n * n].reshape(-1, n); F = abs(np.fft.fft(z * np.hanning(n), axis=1)) ** 2 / (n * np.hanning(n).sum()) ; f = np.fft.fftfreq(n, 1 / N.FS); m = (abs(f - 5e6) < 2.1e6) & (abs(f - 5e6) > 1e5); p = N.db(F[:, m].sum(1)); lo = np.median(p); on = p > lo + 4
        np.savez(f'{OUT}/level{gain}.npz', p=p); k = np.flatnonzero(np.diff(np.r_[0, on, 0])); runs = [(b - a) * n / N.FS * 1e3 for a, b in zip(k[::2], k[1::2])]; good = sum(.3 < x < .6 for x in runs); say(f'the Radxa here, receiver gain {gain}: between packets {lo:.1f} dBFS, highest {p.max():.1f}, median of what is 4 dB above {np.median(p[on]) if on.any() else float("nan"):.1f}; {good} bursts of 0.3 to 0.6 ms in {len(p) * n / N.FS:.1f} s (20 a second are sent)')
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as e: say('level:', repr(e))
    finally: shutil.rmtree(d, ignore_errors=True)
rc = 1; stop = threading.Event()
try:
    far = start('far', SSH + [f'cd ~/mt7921-tx && sudo PYTHONPATH=~/mt7921-sdr/py OPENBLAS_NUM_THREADS=1 PER={os.environ["PER"]} POWER={os.environ["POWER"]} RMCS={os.environ.get("RMCS", "qam34")} SPOIL={os.environ.get("SPOIL") or 0} python3 far8.py air/tools {(A - 5000) // 5} {B} link5 0' + ' dry' * DRY], 'ready', stdin=subprocess.PIPE); wait('far', 35); os.sched_setaffinity(0, T.quiet_cpus()); ping(30); say('dry' if DRY else 'ON AIR', 'the Radxa alone'); t00 = time.monotonic(); tell('go'); time.sleep(.5); [level(q) for q in map(int, os.environ.get('LEVELS', '').split())]
    start('chip', [H + '.cache/mt-tx/modem/devourer-cfo/build/rxdemo'], 'entering RX loop', env=env); wait('chip', 20); t1 = time.monotonic(); time.sleep(ALONE); t2 = time.monotonic(); say(f'heard in {ALONE} s alone: {len(HEARD)} packets'); tk = time.time(); g = start('gnu', [sys.executable, '-I', M + 'fast.py', H + '.cache/mt-tx/mt7921air/tools', str(A), '0', 'radio'], 'running', env=gnu); wait('gnu', 15); time.sleep(.3)
    say('both')
    try:
        if open(G).read().strip() != 'NY'[DRY]: raise RuntimeError('tx_dry')
        tell('both'); t3 = time.monotonic(); threading.Thread(target=own, args=(stop,), daemon=True).start(); snd = subprocess.run([sys.executable, '-I', M + 'send.py', OUT + '/mix.json', 'mix', str(SECS)], capture_output=True, text=True, timeout=SECS + 9); say(snd.stdout.strip())
    finally: stop.set(); tell('stop'); end(g)
    time.sleep(.8); ping(30); time.sleep(.2); k = kern(tk); say(f'this PC: transmitter runs (end, samples, gaps, late, ring low) {k}'); [end(p) for p in list(P)]
    subprocess.run(['sudo', '-u', 'USER', 'scp', '-q', *SSH[4:-1], SSH[-1] + ':mt7921-tx/link5/*', OUT + '/'], check=False, timeout=60, stderr=subprocess.DEVNULL) if False else None
    a, b = (min(((x[1] - x[0]), (x[0] + x[1]) / 2, x[2]) for x in q) for q in (PONG[:30], PONG[30:])); json.dump(dict(t00=t3, alone=[t00, t1, t2, t3], k0=a[1] - a[2], k1=b[1] - b[2], a2=a[2], b2=b[2], kern=k, reports=REP, own=OWN), open(OUT + '/run.json', 'w'))
    say(f'reports: {len(REP)} from the Radxa about us, {len(OWN)} from us about it; clocks: round trip {1e3 * a[0]:.2f} ms'); say(open(OUT + '/far.log').read().strip().splitlines()[-1].partition(' ')[2]); rc = int(not (k and all(x[0] == 1 for x in k)))
except (RuntimeError, OSError, subprocess.TimeoutExpired) as e: say('STOPPED:', repr(e))
finally: stop.set(); [end(p) for p in list(P)]
sys.exit(rc)
