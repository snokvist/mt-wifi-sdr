# mt-wifi-sdr evidence (FINDINGS "TX"): B/W NTSC (525 lines, interlaced) as narrow FM for the streamed I/Q path.
#   vid.py gen OUT.npy SECS RATE [LABEL]      DC words for mt_tone.py --play-npy (levels: env ZERO, DEV, BW)
#   vid.py sim IN.npy RATE OUT.cs16 SNR_DB    what a 20 MS/s receiver would see: samples held, noise; carrier at +5 MHz
#   vid.py cut OUTDIR/PREFIX T0 SECS OUT.cs16 a piece of an air_sweep.py recording (u64) for the decoder
# Levels: ZERO is the IRE value on the carrier (-40: sync tip, as analog goggles need on the 8812BU), DEV the frequency span
# -40 to 100 IRE (Hz), BW the video low-pass (Hz). SYNC: the sync tip (IRE, default -40). HALF=0: two equal fields of 262 lines
# without half-line pulses (no equalising pulses, vertical sync of 3 whole lines), as game consoles send it.
import json, os, sys
import numpy as np
H, OV = 63.5555556e-6, 4
true = lambda r: 128e6 * 256 / round(128e6 * 256 / r)
def card(label):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new('L', (640, 484), 60); d = ImageDraw.Draw(im); ft = lambda s: ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', s)
    for i in range(8): d.rectangle([40 + i * 70, 30, 109 + i * 70, 120], fill=int(i * 255 / 7))
    d.rectangle([40, 130, 599, 175], fill=0); im.paste(Image.fromarray(np.tile(np.linspace(0, 255, 560), (40, 1)).astype(np.uint8)), (40, 133))
    for k, w in enumerate((16, 12, 8, 6, 5, 4)):                             # vertical stripes: how fine the picture is
        for x in range(40 + k * 95, 125 + k * 95, 2 * w): d.rectangle([x, 190, x + w - 1, 240], fill=230)
    d.text((40, 255), 'MT7922 FM', font=ft(60), fill=255); d.text((430, 255), label, font=ft(60), fill=255); d.rectangle([10, 10, 629, 473], outline=200, width=3); return im
def gen(secs, rate, label, zero, dev, bw):
    from PIL import ImageDraw, ImageFont
    from scipy.signal import firwin, lfilter
    r = true(rate); hi = r * OV; n = int(secs * rate) * OV; base = card(label); ft = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 50)
    b = firwin(41, bw, fs=hi); st = np.ones(40) * 0.0; out = np.empty(n // OV, '<u4'); ph = 0.0; tip = float(os.environ.get('SYNC', -40)); half = os.environ.get('HALF', '1') != '0'; F = (525 if half else 524) * H; k0 = 0; f = 0; st = None
    while k0 < n:
        k1 = min(n, int(np.ceil((f + 1) * F * hi))); t = np.arange(k0, k1) / hi - f * F
        im = base.copy(); d = ImageDraw.Draw(im); d.text((40, 350), f'{f:04d}', font=ft, fill=255); x = 200 + (f * 6) % 360; d.ellipse([x, 345, x + 60, 405], fill=255)
        pic = np.asarray(im, np.float32) * (92.5 / 255) + 7.5
        hl = np.minimum((t / (H / 2)).astype(int), 1049); y = t - hl * (H / 2); ln = hl // 2; u = t - ln * H; fh = hl % 525
        v = np.zeros(len(t), np.float32)                                      # blanking
        row = np.where((ln >= 20) & (ln < 262), 2 * (ln - 20), np.where(ln >= 283, 2 * (ln - 283) + 1, -1)) if half else np.where(ln % 262 >= 20, 2 * (ln % 262 - 20), -1); col = (u - 10.7e-6) / 51.4e-6 * 639
        m = (row >= 0) & (row < 484) & (col >= 0) & (col <= 639); v[m] = pic[row[m], (col[m] + 0.5).astype(int)]
        if half: v[(fh >= 18) & (u < 4.7e-6)] = tip; v[((fh < 6) | ((fh >= 12) & (fh < 18))) & (y < 2.3e-6)] = tip; v[(fh >= 6) & (fh < 12) & (y < 27.1e-6)] = tip
        else: v[u < np.where((ln % 262 >= 3) & (ln % 262 < 6), H - 4.7e-6, 4.7e-6)] = tip
        if st is None: st = np.zeros(40)
        v, st = lfilter(b, 1, v, zi=st); p = ph + np.cumsum(2 * np.pi * (v - zero) * dev / 140 / hi); ph = p[-1] % (2 * np.pi)
        z = 512 * np.exp(1j * p[(-k0) % OV::OV]); a = (k0 + OV - 1) // OV
        i = np.round(-1024 + z.real).astype(int); q = np.round(-2 + 0.96 * z.imag + 0.01 * z.real).astype(int); out[a:a + len(z)] = (i & 0xfff) | (q & 0xfff) << 16
        k0 = k1; f += 1
    return out
if __name__ == '__main__':
    cmd, *a = sys.argv[1:]
    if cmd == 'gen': np.save(a[0], gen(float(a[1]), float(a[2]), a[3] if len(a) > 3 else '', float(os.environ.get('ZERO', -40)), float(os.environ.get('DEV', 2e6)), float(os.environ.get('BW', 2e6))))
    if cmd == 'sim':
        w = np.load(a[0]); s = lambda x: np.where(x >= 2048, x.astype(int) - 4096, x.astype(int)); i = s(w & 0xfff) + 1024; q = (s(w >> 16 & 0xfff) + 2 - 0.01 * i) / 0.96
        r = true(float(a[1])); n = int(len(w) / r * 20e6); z = (i + 1j * q)[np.minimum((np.arange(n * 4) / 80e6 * r).astype(int), len(w) - 1)].reshape(-1, 4).mean(1)
        g = np.random.default_rng(1); sg = 512 / 10 ** (float(a[3]) / 20) / np.sqrt(2); z = z * np.exp(2j * np.pi * 0.25 * np.arange(n)) + sg * (g.normal(size=n) + 1j * g.normal(size=n))
        np.stack([z.real, z.imag], 1).round().astype('<i2').tofile(a[2])
    if cmd == 'cut':
        pre, t0, secs = a[0], float(a[1]), float(a[2]); m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
        ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]); w = np.memmap(pre + '.u64', '<u8', mode='r')
        k0, k1 = np.searchsorted(ix['t'], [t0, t0 + secs]); k1 = min(k1, len(w) // nb); x = w[k0 * nb:k1 * nb]; s = lambda v: np.where(v >= 2048, v.astype(np.int32) - 4096, v.astype(np.int32))
        gaps = int(np.sum(np.diff(ix['seq'][k0:k1].astype(np.int64)) != 1)); np.stack([s(x & 0xfff) * 8, s(x >> 12 & 0xfff) * 8], 1).astype('<i2').tofile(a[3]); print(f'{k1 - k0} banks, {gaps} gaps, fs {fs}, centre {m["centre_hz"]}')
