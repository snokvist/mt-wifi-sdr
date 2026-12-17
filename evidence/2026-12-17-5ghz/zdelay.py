# mt-wifi-sdr evidence (FINDINGS.md "5 GHz, chain 1"); needs SDR mode and /sys/kernel/debug/mt7921_sdr. Run with python3 -I.
import sys, numpy as np
fn, fs = sys.argv[1], float(sys.argv[2])*1e6
w = np.fromfile(fn, '<u4')
i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
p = i.astype(np.float32)**2 + q.astype(np.float32)**2
z = (w == 0).astype(np.int8); d = np.diff(np.concatenate(([0], z, [0])))
s = np.flatnonzero(d == 1); e = np.flatnonzero(d == -1); L = e - s
big = L >= 16; s, L = s[big], L[big]
n = int(fs*0.2e-6)   # 0.2 us blocks
blk = p[:len(p)//n*n].reshape(-1, n).mean(1); floor = np.percentile(blk, 10)
hot = blk > 10*floor
# for each run: walk back from the run start to the first block of the burst (last cold->hot edge)
delays = []
for a in s:
    b = a // n - 1
    k = b
    while k > 0 and hot[k] and b - k < 500: k -= 1
    if hot[b] and b - k < 500: delays.append((b - k) * 0.2)
delays = np.array(delays)
print(f'{fn.split("/")[-1]}: {len(s)} runs, length mode {np.bincount(L).argmax()} words = {np.bincount(L).argmax()/fs*1e6:.2f} us; inside a burst: {len(delays)}')
if len(delays):
    h = np.bincount(np.round(delays).astype(int))
    print('  delay from burst start to run (us): p10 %.1f median %.1f p90 %.1f; most common: %s' % (np.percentile(delays,10), np.median(delays), np.percentile(delays,90), ', '.join(f'{k} us x{h[k]}' for k in np.argsort(h)[::-1][:5])))
