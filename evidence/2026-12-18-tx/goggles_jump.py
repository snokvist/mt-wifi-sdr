# mt-wifi-sdr evidence (FINDINGS "TX"): when the goggles put the whole picture sideways (their own recording, 60 fields/s).
#   ffmpeg -i REC.ts -vf "crop=960:720:160:0,scale=960:360,format=gray" -f rawvideo REC.gray; goggles_jump.py REC.gray NAME:T0:T1[:LINE0:LINE1] ...
# Shift of each field against the median field over lines LINE0-LINE1 (default 140-182, the card's stripes), in columns of 960.
import sys
import numpy as np
x = np.memmap(sys.argv[1], 'u1', 'r').reshape(-1, 360, 960)
for arg in sys.argv[2:]:
    n, t0, t1, *l = arg.split(':'); a, b = map(int, l or (140, 182)); k0 = int(float(t0) * 60); f = x[k0:int(float(t1) * 60), a:b].astype(np.float32)
    f = f - f.mean(-1, keepdims=True); r = np.median(f, 0); r = r - r.mean(-1, keepdims=True)
    c = np.fft.irfft((np.fft.rfft(f, axis=-1) * np.conj(np.fft.rfft(r, axis=-1))).sum(-2), n=960, axis=-1)
    m = np.roll(c, 40, -1)[:, :81].argmax(-1) - 40; v, k = np.unique(m, return_counts=True); ch = np.flatnonzero(abs(np.diff(m)) > 6) + 1
    print(f'{n}: {len(m)} fields; columns (fields): ' + ' '.join(f'{p}({q})' for p, q in zip(v, k) if q > 2) + f'; {len(ch)} jumps, fields between them: ' + ' '.join(map(str, np.diff(ch)[:30])))
