# mt-wifi-sdr evidence (FINDINGS "TX"): the carrier switches itself off now and then; which step of the start brings it back?
#   sudo python3 -I revive.py run RXTEST OUTDIR BURSTS HOLD     bursts of mt_tone.py --revive, one 8812BU recording
#   python3 -I revive.py eval OUTDIR                            every change of the carrier, with the step just before it
import json, os, re, subprocess, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1] == 'run':
    rxt, out, n, hold = sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5]); secs = round(n * (hold + 0.6) + 2)
    p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', str(secs), '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for ln in p.stdout:
        if '"streaming"' in ln: break
    import threading; threading.Thread(target=p.stdout.read, daemon=True).start(); rc = 0
    with open(out + '/log.txt', 'w') as f:
        for i in range(n):
            if p.poll() is not None: print('recording over before burst', i); rc = 1; break
            r = subprocess.run([sys.executable, '-I', HERE + '/mt_tone.py', '--hold', str(hold), '--dc', '-512,-2', '--revive', '0.2'], capture_output=True, text=True, timeout=30); f.write(r.stdout); f.flush()
            if r.returncode or 'restored' not in r.stdout or 'MISMATCH' in r.stdout: print('burst', i, 'FAILED', r.stdout[-300:], r.stderr[-300:]); rc = 1; break
            time.sleep(0.1)
    p.wait(timeout=60); sys.exit(rc)
from scipy.fft import fft
out = sys.argv[2]; pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
near = np.abs(np.fft.fftfreq(nb, 1 / fs) - rx) < 1e5; win = np.hanning(nb).astype(np.float32); L = np.empty(nk); s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int32) - 4096, (x & 0xfff).astype(np.int32)).astype(np.float32)
for a in range(0, nk, 256):
    x = np.asarray(w[a * nb:min(nk, a + 256) * nb]).reshape(-1, nb); z = s12(x) + 1j * s12(x >> 12); L[a:a + len(x)] = 10 * np.log10((np.abs(fft((z - z.mean(1, keepdims=True)) * win, axis=1, workers=6)[:, near]) ** 2).sum(1))
ev = [(float(t), n.strip(), r) for t, n, r in re.findall(r'^([\d.]{14,}) (tone on|step [a-zA-Z0-9]+(?: start)?|restored)(.*)$', open(out + '/log.txt').read(), re.M)]; te = np.array([e[0] for e in ev])
top = np.percentile(L, 90); st = (L > top - 12).astype(int); ch = np.flatnonzero(np.diff(st)) + 1; cuts = 0; back = {}
print(f'carrier level {top:.0f} dB, floor {np.percentile(L, 2):.0f} dB; {sum(e[1] == "tone on" for e in ev)} bursts, {st.sum() * nb / fs:.1f} s of carrier'); dead = None
for k in ch:
    t = T[k]; j = int(np.searchsorted(te, t + 0.002)) - 1; name, d = (ev[j][1], (t - te[j]) * 1e3) if j >= 0 else ('-', 0); nxt = ev[j + 1][1] if j + 1 < len(ev) else '-'
    if not st[k]:
        if nxt == 'restored' and te[j + 1] - t < 0.03 or name == 'restored': dead = None; continue           # the normal end
        dead = t; h = L[k:k + 20]; print(f'  OFF at {t - T[0]:8.3f} s, {d:6.1f} ms after "{name}", level then {np.median(h):.0f} dB'); cuts += 1
    elif dead: print(f'   back after {(t - dead) * 1e3:7.1f} ms, {d:5.1f} ms after "{name}"'); back[name] = back.get(name, 0) + (t - dead > 0.003); dead = None
print(f'{cuts} times off; back after: {back}'); odd = [e for e in ev if ':' in e[2] and '->' in e[2]]; print('registers that changed on their own:', [(round(e[0] - T[0], 3), e[1], e[2].strip()) for e in odd][:12] or 'none')
