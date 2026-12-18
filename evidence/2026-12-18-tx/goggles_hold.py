# mt-wifi-sdr evidence (FINDINGS "TX"): how well the goggles hold each numbered video, from their own recording (60 fields/s).
#   ffmpeg -i REC.ts -vf "crop=960:720:160:0,scale=960:360,format=gray" -f rawvideo REC.gray
#   goggles_hold.py REF.gray:T0:T1 NAME=REC.gray:T0:T1 ...     REF: a steady stretch (video 10)
# held: the field matches the reference (correlation over 0.8 at its best shift, at most 8 lines and 16 columns away). Over the held
# fields: columns = the places the picture sits in (share), changes = how often it goes from one to the other; white - black = the
# two outer grey bars; noise = within the flat area under the text. longest = the longest stretch without a broken field.
import sys
import numpy as np
from itertools import groupby
def load(a): f, t0, t1 = a.rsplit(':', 2); return np.memmap(f, 'u1', 'r').reshape(-1, 360, 960)[int(float(t0) * 60):int(float(t1) * 60)]
def prep(f): s = f.reshape(len(f), 180, 2, 240, 4).mean((2, 4)); return s - s.mean((1, 2), keepdims=True)
R = load(sys.argv[1]); ref = prep(np.median(R, 0)[None])[0]; rl = np.median(R[:, 140:182], 0).astype(np.float32); rl -= rl.mean(-1, keepdims=True)
for arg in sys.argv[2:]:
    n, a = arg.split('=', 1); x = load(a); s = np.concatenate([prep(x[i:i + 100]) for i in range(0, len(x), 100)])
    c = np.fft.irfft2(np.fft.rfft2(s) * np.conj(np.fft.rfft2(ref)), s=ref.shape) / np.sqrt((s * s).sum((1, 2)) * (ref * ref).sum() + 1e-9)[:, None, None]
    k = c.reshape(len(s), -1).argmax(1); y, z = np.unravel_index(k, ref.shape); ok = (c.reshape(len(s), -1).max(1) > 0.8) & (abs((y + 90) % 180 - 90) <= 4) & (abs((z + 120) % 240 - 120) <= 4)
    if ok.sum() < 5: print(f'{n}: held {ok.mean() * 100:.0f} % of {len(x)} fields'); continue
    f = x[:, 140:182].astype(np.float32); f -= f.mean(-1, keepdims=True); q = np.fft.irfft((np.fft.rfft(f, axis=-1) * np.conj(np.fft.rfft(rl, axis=-1))).sum(-2), n=960, axis=-1)
    m = np.roll(q, 40, -1)[:, :81].argmax(-1) - 40; p = np.round(m / 12).astype(int); v, num = np.unique(p[ok], return_counts=True); both = ok[1:] & ok[:-1]; h = x[ok].astype(np.float32)
    con = np.median(h[:, 40:80, 800:860].mean((1, 2)) - h[:, 40:80, 95:150].mean((1, 2))); g = h[:, 312:345, 120:840]
    print(f'{n}: held {ok.mean() * 100:5.1f} % of {len(x)} fields, longest {max((len(list(g_)) for o, g_ in groupby(ok) if o)) / 60:.1f} s; columns ' + ', '.join(f'{12 * a_} {b_ / ok.sum() * 100:.0f} %' for a_, b_ in zip(v, num) if b_ > 2)
          + f', changes {(both & (p[1:] != p[:-1])).sum() / (both.sum() / 60):.1f}/s; white - black {con:.0f}; noise {np.median(g.std((1, 2))):.1f}')
