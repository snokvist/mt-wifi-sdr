# mt-wifi-sdr evidence (FINDINGS "TX"): several short bursts in one recording (both 8812BUs), one per playback setup.
#   sudo python3 -I air_sweep.py RXTEST OUTDIR SECONDS HOLD CLOCK:RATE_MSPS:CHUNK_WORDS:tone|qpsk|vidA|vidB|npy=FILE|tx=FILE.cs16[:nort][:r0][:nc] ...
# tx= sends through the driver's MT7921_SDR_TX (tools/sdr_tx.py as of d6902eb, since then without bursts; env TXCMD: that script), the others through mt_tone.py.
# BUSES=8 (default 1,8): the receivers to record with. Stops at the first driver error (an underrun, end 4, is only reported). Writes OUTDIR/bursts.json for air_eval.py.
import json, os, re, signal, subprocess, sys, threading, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); RXT, OUT, SECS, HOLD = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
D = '/sys/kernel/debug/mt7921_sdr/'; BUSES = os.environ.get('BUSES', '1,8').split(',')
cfg = []
for c in sys.argv[5:]:                                      # make every waveform before anything is on
    clk, rate, chunk, kind = c.split(':')[:4]; rate = float(rate) * 1e6; n = 24576 if clk == 'loop' else int(rate * HOLD)
    f = f'{OUT}/w-{kind}-{rate:.0f}.npy'
    if kind.startswith('tx='):
        o = c.split(':')[4:]; cfg.append(dict(name=' '.join([os.path.basename(kind)[:-5], 'tx', *o]), opt=o, clk=clk, rate=rate, chunk=int(chunk), kind='tx', ftone=0, file=kind[3:])); continue
    if kind.startswith('npy='): f = kind[4:]; o = c.split(':')[4:]; b = os.path.basename(f)[:-4]; cfg.append(dict(name=' '.join([b if b.startswith('bench') else 'video ' + b, *o]), opt=o, clk=clk, rate=rate, chunk=int(chunk), kind='npy', ftone=0, file=f)); continue
    if f in [x['file'] for x in cfg]: cfg.append(dict(next(x for x in cfg if x['file'] == f), name=c, clk=clk, chunk=int(chunk))); continue
    if kind == 'qpsk':
        subprocess.run([sys.executable, '-I', HERE + '/qpsk.py', 'gen', f, str(HOLD)], check=True, env=dict(os.environ, QFS=str(rate))); ftone = 0
    elif kind.startswith('vid'):                            # vidA: sync tip on the carrier, vidB: 30 IRE on it (vid.py)
        subprocess.run([sys.executable, '-I', HERE + '/vid.py', 'gen', f, str(HOLD), str(rate), kind[3:]], check=True,
                       env=dict(os.environ, ZERO='-40' if kind == 'vidA' else '30')); ftone = 0
    else:
        k = round(1e6 * 24576 / rate); ftone = k * rate / 24576     # whole periods per ring, so a loop has no seam
        x = 512 * np.exp(2j * np.pi * k * (np.arange(int(rate * HOLD)) % 24576) / 24576)
        i = np.round(-1024 + x.real).astype(int); q = np.round(-2 + 0.96 * x.imag + 0.01 * x.real).astype(int)
        np.save(f, ((i & 0xfff) | (q & 0xfff) << 16).astype('<u4'))
    cfg.append(dict(name=c, clk=clk, rate=rate, chunk=int(chunk), kind=kind, ftone=ftone, file=f))
ok, procs = set(), []
def reader(name, p):
    for ln in p.stdout:
        if '"streaming"' in ln: ok.add(name)
for name, ex in (('bus1', ['--bus', '1', '--port', '1', '--gapped']), ('bus8', ['--bus', '8', '--port', '1'])):
    if name[3:] not in BUSES: continue
    p = subprocess.Popen([RXT, '--pid', '0xb812', *ex, '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', SECS,
                          '--rec', f'{OUT}/{name}', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    threading.Thread(target=reader, args=(name, p), daemon=True).start(); procs.append(p)
t0 = time.monotonic()
while len(ok) < len(BUSES) and time.monotonic() - t0 < 15 and all(p.poll() is None for p in procs): time.sleep(0.05)
done, rc = [], 0
if len(ok) < len(BUSES): print('receivers not streaming:', ok); rc = 1
for c in cfg if not rc else []:
    if any(p.poll() is not None for p in procs): print('recording over before', c['name']); rc = 1; break
    open(D + 'dplay_chunk', 'w').write(str(c['chunk']))
    opt = c.get('opt', c['name'].split(':')[4:])      # :nort: the feeder at normal priority; :r0: no re-arming; :nc: no check
    if c['kind'] == 'tx':
        rt = [] if 'nort' in opt else ['chrt', '-f', '60', 'taskset', '-c', subprocess.run([sys.executable, '-I', HERE + '/quiet_cpu.py'], capture_output=True, text=True, check=True).stdout.split()[0]]
        r = subprocess.run([*rt, sys.executable, '-I', os.environ.get('TXCMD', HERE + '/../../tools/sdr_tx.py'), c['file'], str(c['rate']), str(HOLD)], capture_output=True, text=True, timeout=40)
    else: r = subprocess.run([sys.executable, '-I', HERE + '/mt_tone.py', '--hold', str(HOLD), '--dc', '-1024,-2', '--play', 'x', '--play-npy', c['file'],
                        '--play-rate', str(c['rate']), '--play-clock', c['clk'], *(['--rearm', '0'] if 'r0' in opt else []), *(['--no-check'] if 'nc' in opt else []), *(['--no-rt'] if 'nort' in opt else [])], capture_output=True, text=True, timeout=40)
    a = re.search(r'([\d.]+) play start', r.stdout); b = re.search(r'([\d.]+) play x.*?: (\d+) of \d+ samples in (\d+) us.*?end (\d)(.*)', r.stdout)
    if r.returncode or not a or not b or b[4] not in '14' or 'restored' not in r.stdout or 'MISMATCH' in r.stdout:
        print(c['name'], 'FAILED:', r.stdout[-400:], r.stderr[-400:]); rc = 1; break
    c.update(t0=float(a[1]), us=int(b[3]), t1=float(b[1]), played=int(b[2]), end=int(b[4]), log=r.stdout); done.append(c)
    print(f"{c['name']:22s} played {c['played']} in {c['us']} us, end {c['end']}", re.sub(r'.*counter\), |; wall.*', '', b[5]), '; ring ' + ' '.join(re.findall(r'feeder: (low .*)', r.stdout)), flush=True)
    time.sleep(0.1)
for p in procs:                                             # the bursts are over: no need to wait for SECONDS
    if p.poll() is None: p.send_signal(signal.SIGINT)
for p in procs: p.wait(timeout=90)
json.dump(done, open(OUT + '/bursts.json', 'w')); sys.exit(rc)
