# mt-wifi-sdr evidence (FINDINGS "TX"). Both RTL8812BUs (receive only; bus 1 port 1 at USB 2, 20 MS/s gapped; bus 8
# port 1, 20 MS/s) record at 5800 MHz through wsdr::Receiver while mt_tone.py runs one MT7922 burst at 5805 MHz.
# Per receiver: the spectrum while the tone is on against before and after it; the tone at +5 MHz, and every
# line that is there only during the burst (in case the carrier is somewhere else).
# usage: sudo [TONE=vendor_tone.py] python3 -I tx_watch.py RXTEST OUTDIR GAIN812 -- [tone script args]
import json, os, subprocess, sys, time
import numpy as np
RXT, OUT, G = sys.argv[1], sys.argv[2], sys.argv[3]
TONE_ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
FC, FT = 5800e6, 5805e6
RXS = {'bus1': ['--bus', '1', '--port', '1', '--gapped'], 'bus8': ['--bus', '8', '--port', '1']}


def s12(x):
    x = (x & 0xfff).astype(np.int32)
    return np.where(x >= 2048, x - 4096, x)


def psd_of(w, idx, nb, fs, t0, t1):
    sel = np.flatnonzero((idx['t'] >= t0) & (idx['t'] + nb / fs <= t1) & ((idx['fl'] & 1) == 0))
    if len(sel) == 0:
        return None, 0
    win = np.hanning(nb); acc = 0
    for k in sel[:400]:
        x = s12(w[k]) + 1j * s12(w[k] >> 12)
        acc = acc + np.abs(np.fft.fftshift(np.fft.fft(x * win))) ** 2
    return acc / min(len(sel), 400) / (fs * (win ** 2).sum()) / 2048 ** 2, len(sel)   # dBFS^2/Hz scale


procs = {}
for name, extra in RXS.items():
    procs[name] = subprocess.Popen([RXT, '--pid', '0xb812', *extra, '--freq', f'{FC:.0f}', '--rate', '2', '--gain', G,
                                    '--seconds', os.environ.get('RXSECS', '24'), '--rec', os.path.join(OUT, name), '--rec-format', 'u64'],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
import threading
ok = set()


def reader(name, p):
    for ln in p.stdout:
        if '"streaming"' in ln:
            ok.add(name)


for name, p in procs.items():
    threading.Thread(target=reader, args=(name, p), daemon=True).start()
t0 = time.monotonic()
while time.monotonic() - t0 < 15 and len(ok) < 2:
    time.sleep(0.2)
if len(ok) < 2:
    print('receivers not streaming:', ok)
time.sleep(2.0)                                                     # tone-off reference
tone = subprocess.run([sys.executable, '-I', os.path.join(HERE, os.environ.get('TONE', 'mt_tone.py')), *TONE_ARGS], capture_output=True, text=True,
                      timeout=40)
print(tone.stdout.strip()); print(tone.stderr.strip()) if tone.stderr.strip() else None
t_on = t_off = None
for ln in tone.stdout.splitlines():
    if 'tone on' in ln:
        t_on = float(ln.split()[0])
    if 'restored' in ln:
        t_off = float(ln.split()[0])
for p in procs.values():
    p.wait(timeout=60)
if t_on is None or t_off is None:
    sys.exit('no burst times')
res = {}
for name in RXS:
    pre = os.path.join(OUT, name)
    meta = json.load(open(pre + '.json'))
    idx = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.fromfile(pre + '.u64', '<u8'); nb = meta['bank_samples']; nk = min(len(idx), len(w) // nb)
    w = w[:nk * nb].reshape(nk, nb); idx = idx[:nk]; fs = meta['sample_rate']
    fr = (meta['centre_hz'] + np.fft.fftshift(np.fft.fftfreq(nb, 1 / fs))) / 1e6
    p_on, n_on = psd_of(w, idx, nb, fs, t_on + 0.2, t_off - 0.1)
    p_off, n_off = psd_of(w, idx, nb, fs, t_on - 2.0, t_on - 0.1)
    p_aft, n_aft = psd_of(w, idx, nb, fs, t_off + 0.3, t_off + 2.3)
    if p_on is None or p_off is None:
        print(f'{name}: no banks in the windows'); continue
    band = np.abs(fr - meta['centre_hz'] / 1e6) < 0.4 * fs / 1e6
    d = 10 * np.log10(p_on / p_off)
    k = np.flatnonzero(np.abs(fr - FT / 1e6) < 0.1)
    kt = k[np.argmax(p_on[k])]
    print(f'{name} ({n_off}/{n_on}/{n_aft} banks off/on/after): at {fr[kt]:.4f} MHz on {10*np.log10(p_on[kt]*fs/nb):.1f} dBFS, '
          f'off {10*np.log10(p_off[kt]*fs/nb):.1f}, after {10*np.log10(p_aft[kt]*fs/nb) if p_aft is not None else float("nan"):.1f}; '
          f'floor on/off {10*np.log10(np.median(p_on[band])):.1f}/{10*np.log10(np.median(p_off[band])):.1f} dBFS/Hz')
    top = np.argsort(np.where(band, d, -99))[::-1][:6]
    print('   lines only during the burst (MHz: +dB over off): ' + ', '.join(f'{fr[i]:.3f}: +{d[i]:.1f}' for i in sorted(top) if d[i] > 6))
    tr = []                                     # strongest line every 0.25 s (receiver DC +-30 kHz left out): kHz from 5805, dBFS
    keep = band & (np.abs(fr - meta['centre_hz'] / 1e6) > 0.03)
    for t in np.arange(t_on - 0.5, t_off + float(os.environ.get('AFTER', '0.75')), 0.25 if os.environ.get('AFTER') is None else 1.0):
        sel = np.flatnonzero((idx['t'] >= t) & (idx['t'] < t + 0.25) & ((idx['fl'] & 1) == 0))[:60]
        if len(sel):
            x = np.stack([s12(w[k]) + 1j * s12(w[k] >> 12) for k in sel]) * np.hanning(nb)
            P = np.mean(np.abs(np.fft.fftshift(np.fft.fft(x, axis=1), axes=1)) ** 2, axis=0) / (np.hanning(nb).sum() * 2048) ** 2
            j = np.flatnonzero(keep)[np.argmax(P[keep])]
            tr.append((round(float(t - t_on), 2), round(float((fr[j] - FT / 1e6) * 1e3)), round(float(10 * np.log10(P[j - 4:j + 5].sum())), 1)))
    print('   strongest line from tone-on (s: kHz from 5805, dBFS): ' + ' '.join(f'{t:+.2f}:{f:+d}/{v}' for t, f, v in tr))
    if os.environ.get('EXPECT'):                                     # levels at given kHz offsets from 5805 (+- 3 bins)
        out = []
        for khz in map(float, os.environ['EXPECT'].split(',')):
            j = int(np.argmin(np.abs(fr - (FT / 1e6 + (khz + float(os.environ.get('XO_' + name, 0))) / 1e3))))  # XO_bus1: crystal offset, kHz
            jj = j - 3 + int(np.argmax(p_on[j - 3:j + 4]))
            out.append(f'{khz:+g} kHz: {fr[jj]:.4f} MHz {10*np.log10(p_on[jj]*fs/nb):.1f} dBFS (off {10*np.log10(p_off[jj]*fs/nb):.1f})')
        print('   expected: ' + '; '.join(out))
    res[name] = dict(trace=tr, tone_on=float(10*np.log10(p_on[kt]*fs/nb)), tone_off=float(10*np.log10(p_off[kt]*fs/nb)))
    if not os.environ.get('KEEP'):
        os.remove(pre + '.u64')
json.dump(dict(args=TONE_ARGS, t_on=t_on, t_off=t_off, res=res), open(os.path.join(OUT, 'tx_watch.json'), 'w'))
