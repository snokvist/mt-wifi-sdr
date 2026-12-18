# mt-wifi-sdr evidence (FINDINGS "TX"): how steady the HDZero goggles' own recording of the numbered videos is.
#   ffmpeg -i REC.ts -vf "crop=960:720:160:0,scale=480:360,format=gray" -f rawvideo REC.gray; goggles_eval.py REC.gray NAME:T0:T1 ...
# Each frame against the median frame of the first one given (a steady one), over 2 x 2 pixels, at its best shift (normalized cross-
# correlation, any shift; blind to brightness and contrast). held: match over 0.8 and shifted at most 8 of 360 lines and 8 of 480 columns.
# bend: how much the shift of the top, middle and bottom third differs. grey: the flat area under the text.
import sys
import numpy as np
x = np.memmap(sys.argv[1], 'u1', 'r').reshape(-1, 360, 480); ref = None
def prep(f): s = f.reshape(len(f), 180, 2, 240, 2).mean((2, 4)); return s - s.mean((1, 2), keepdims=True)
def shift(s, r):
    c = np.fft.irfft2(np.fft.rfft2(s) * np.conj(np.fft.rfft2(r)), s=r.shape) / np.sqrt((s * s).sum((1, 2)) * (r * r).sum() + 1e-9)[:, None, None]
    k = c.reshape(len(s), -1).argmax(1); y, z = np.unravel_index(k, r.shape); h, w = r.shape
    return c.reshape(len(s), -1).max(1), 2 * ((y + h // 2) % h - h // 2), 2 * ((z + w // 2) % w - w // 2)
for a in sys.argv[2:]:
    n, t0, t1 = a.split(':'); fr = x[int(float(t0) * 60):int(float(t1) * 60)]; s = prep(fr)
    if ref is None: ref = np.median(s, axis=0); ref -= ref.mean()
    c, dy, dx = shift(s, ref); ok = (c > 0.8) & (abs(dy) <= 8) & (abs(dx) <= 8)
    b = np.array([shift(s[:, i:i + 60] - s[:, i:i + 60].mean((1, 2), keepdims=True), ref[i:i + 60] - ref[i:i + 60].mean())[2] for i in (0, 60, 120)]); bend = np.ptp(b, axis=0)
    g = fr[:, 312:345, 60:420].astype(np.float32); m = g.mean((1, 2))
    print(f'{n:>4s}: held {ok.mean() * 100:5.1f} % of {len(fr)} frames, match median {np.median(c):.2f}; shift 5-95 %: lines {np.percentile(dy, 5):.0f}..{np.percentile(dy, 95):.0f}, '
          f'columns {np.percentile(dx, 5):.0f}..{np.percentile(dx, 95):.0f}; bend median {np.median(bend):.0f}, 95 % {np.percentile(bend, 95):.0f}; grey 5-95 %: {np.percentile(m, 5):.0f}-{np.percentile(m, 95):.0f}, '
          f'frame to frame {np.median(abs(np.diff(m))):.1f}')
