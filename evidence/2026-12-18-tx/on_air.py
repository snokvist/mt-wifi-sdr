# mt-wifi-sdr evidence (FINDINGS "TX"): was every burst of an air_sweep.py recording really on air?   on_air.py OUTDIR
# Level at 5805 MHz (+-1.5 MHz) in each burst against the gap before it, and how the registers read back in silent ones.
import json, re, sys
import numpy as np
out = sys.argv[1]; B = json.load(open(out + '/bursts.json')); pre = out + '/bus8'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']; rx = 5805e6 - m['centre_hz']
ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); T = ix['t'][:nk]
s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64)); band = np.abs(np.fft.fftfreq(nb, 1 / fs) - rx) < 1.5e6; win = np.hanning(nb)
def lev(a, b):
    ks = np.arange(*np.searchsorted(T, [a, b])); ks = ks[np.linspace(0, len(ks) - 1, 12).astype(int)] if len(ks) else ks
    return 10 * np.log10(np.median([np.sum(np.abs(np.fft.fft((lambda z: z - z.mean())(s12(w[k * nb:(k + 1) * nb]) + 1j * s12(w[k * nb:(k + 1) * nb] >> 12)) * win)[band]) ** 2) for k in ks])) if len(ks) else np.nan
R = []
for i, c in enumerate(B):
    t0 = c['t1'] - c['us'] / 1e6; on = lev(t0 + 0.03, c['t1'] - 0.03); q = lev(t0 - 0.12, t0 - 0.04); regs = dict(re.findall(r'([0-9a-f]{8})=([0-9a-f]{8})', c.get('log', ''))); regs.update(('on ' + k, v) for k, v in re.findall(r'(fc00|fc08|d008) ([0-9a-f]{8})', c.get('log', '')))
    R.append((on, q, regs)); print(f"{i:2d} {c['name']:22s} level {on:6.1f} dB, gap before {q:6.1f} dB, end {c['end']}, {c['us']/1e6:.3f} s {'' if on > np.nanmax([x[0] for x in R]) - 15 else '  <-- SILENT'}")
top = np.nanmax([x[0] for x in R]); good = [x[2] for x in R if x[0] > top - 15]; bad = [x[2] for x in R if not x[0] > top - 15]; print(f'{len(bad)} of {len(R)} bursts silent; ended early: {sum(c["end"] != 1 for c in B)}')
for k in good[0] if good else []:
    g, b = {x.get(k) for x in good}, {x.get(k) for x in bad}
    if bad and b - g: print(f'   {k}: on-air bursts {g}, silent {b}')
