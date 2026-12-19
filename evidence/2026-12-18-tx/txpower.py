# mt-wifi-sdr evidence (FINDINGS "TX"), results.txt 114 and 116: the tone power field 0x83x0c508 [23:16] against the received level.   sudo python3 -I txpower.py RXTEST OUTDIR
# TRANSMITS: 5805 MHz, owner-approved (2026-12-19: power 0 to 80 at this amplitude, stop at 10 dB over power 0). Plain tone at 1/4 of full-scale samples, 0.6 s each. Stops when a level is 10 dB over power 0 or near the recorder's limit.
import json, os, random, re, signal, subprocess, sys, threading, time
import numpy as np
rxt, out = sys.argv[1:3]; HERE = os.path.dirname(os.path.abspath(__file__)); MT = os.environ.get('MT_TONE', HERE + '/mt_tone.py'); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR); pre = out + '/bus8'; HOLD = 0.6; MAX = 80
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', '100', '--rec', pre, '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok = threading.Event(); threading.Thread(target=lambda: [ok.set() for l in p.stdout if '"streaming"' in l], daemon=True).start()
if not ok.wait(15): p.kill(); sys.exit('receiver not streaming')
DT = [('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]; NB, FS, FC = 0, 20e6, 5.8e9; res = []; s12 = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
def level(a, b):
    end = time.time() + 6
    while time.time() < end:
        ix = np.fromfile(pre + '.banks', dtype=np.dtype(DT), count=os.path.getsize(pre + '.banks') // 32)
        if len(ix) > 100 and ix['t'][-1] > b + 0.02: break
        time.sleep(0.05)
    else: raise SystemExit('the recording does not keep up')
    nb = NB or json.load(open(pre + '.json'))['bank_samples'] if os.path.exists(pre + '.json') else 8192; i, j = np.searchsorted(ix['t'], [a, b]); w = np.memmap(pre + '.u64', '<u8', mode='r'); j = min(j, len(w) // nb); f = np.fft.fftfreq(nb, 1 / FS); near = np.abs(f - 5e6) < 1.5e5; win = np.hanning(nb); L = []; pk = 0
    for k in range(i, j, max(1, (j - i) // 200)): x = np.asarray(w[k * nb:(k + 1) * nb]); z = s12(x) + 1j * s12(x >> 12); pk = max(pk, np.abs(z.real).max(), np.abs(z.imag).max()); P = np.abs(np.fft.fft(z * win)) ** 2 / (win.sum() ** 2) / 2048 ** 2; L.append((P[near].sum() / 1.5, P[~near].sum() / 1.5))
    L = np.array(L); return 10 * np.log10(np.median(L[:, 0])), np.ptp(10 * np.log10(np.percentile(L[:, 0], [5, 95]))), 10 * np.log10(np.median(L[:, 1])), int(pk)
def tone(v):
    assert 0 <= v <= MAX
    r = subprocess.run([sys.executable, '-I', MT, '--hold', str(HOLD), '--dc', '-896,-2', '--power', str(v)], capture_output=True, text=True, timeout=20); a = re.search(r'([\d.]+) tone on', r.stdout); b = re.search(r'([\d.]+) restored', r.stdout)
    if r.returncode or not a or not b or 'MISMATCH' in r.stdout: raise SystemExit(f'tone {v} failed: {r.stdout[-300:]} {r.stderr[-300:]}')
    L, sp, rest, pk = level(float(a[1]) + 0.15, float(b[1]) - 0.1); ref = np.median([x['db'] for x in res if x['power'] == 0]) if res else L; res.append(dict(power=v, db=L, spread=sp, rest=rest, peak=pk)); print(f'power {v}: {L:6.2f} dBFS ({L - ref:+.2f} dB against power 0), spread {sp:.2f}, everything else {rest:.1f}, peak {pk} of 2047', flush=True)
    if L > ref + 10 or L > -8 or pk > 1800: raise SystemExit('level limit: stopped')
arb = op(0x820e3000); rc = 0
try:
    op(0x820e3000, 0, 0x200); time.sleep(0.2)
    for v in (0, 0, 16, 0, 32, 0, 48, 0, 64, 0, 80, 0): tone(v)
    q = [0, 16, 32, 48, 64, 80] * 2; random.Random(1).shuffle(q)
    for v in q: tone(v)
finally:
    op(0x820e3000, 0xffffffff, arb); print('ARB_SCR back:', op(0x820e3000) == arb); json.dump(res, open(out + '/power.json', 'w'))
    if p.poll() is None: p.send_signal(signal.SIGINT)
    p.wait(timeout=90)
z = np.mean([x['db'] for x in res if x['power'] == 0])
for v in sorted({x['power'] for x in res}): d = [x['db'] - z for x in res if x['power'] == v]; print(f'power {v}: {np.mean(d):+.2f} dB, {min(d):+.2f} to {max(d):+.2f}, {len(d)} tones')
