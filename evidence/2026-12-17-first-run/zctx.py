# MT7922 trial (FINDINGS.md). usage: python3 -I zctx.py OUTDIR/cap40_MHZ.bin
# Runs of exact-zero IQ words (>=16) and the signal power around them.
import sys, numpy as np
w = np.fromfile(sys.argv[1], '<u4')
i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
p = (i.astype(np.float64)**2 + q.astype(np.float64)**2)
z = (w == 0).astype(np.int8); d = np.diff(np.concatenate(([0], z, [0])))
s = np.flatnonzero(d == 1); e = np.flatnonzero(d == -1); L = e - s; big = L >= 16
s, e = s[big], e[big]
n = 40  # 1 us
blk = p[:len(p)//n*n].reshape(-1, n).mean(1); floor = np.percentile(blk, 10)
def db(a, b): return 10*np.log10(max(p[a:b].mean(), 1) / floor)
pre = np.array([db(a-200, a-20) for a in s if a > 400])        # 5..0.5 us before
post = np.array([db(b+20, b+200) for b in e if b + 400 < len(p)])
held = np.array([np.sum((i[a-12:a] == i[a-1]) & (q[a-12:a] == q[a-1])) for a in s if a > 20])
gap = np.diff(s) / 40.0
print(f'{sys.argv[1].split("/")[-1]}: {len(s)} runs; floor {10*np.log10(floor):.1f} dB')
print(f'  power 5us before run (dB over floor10%): median {np.median(pre):.1f}, >10dB {np.mean(pre>10)*100:.0f}%')
print(f'  power 5us after  run: median {np.median(post):.1f}, >10dB {np.mean(post>10)*100:.0f}%')
print(f'  random 5us windows: >10dB {np.mean(10*np.log10(np.maximum(blk,1)/floor) > 10)*100:.0f}% (1us blocks)')
print(f'  held identical samples before run (of 12): median {np.median(held):.0f}')
print(f'  spacing between runs (us): p10 {np.percentile(gap,10):.0f} median {np.median(gap):.0f} p90 {np.percentile(gap,90):.0f}')
