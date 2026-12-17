# mt-wifi-sdr evidence (FINDINGS.md "5 GHz, chain 1"); needs SDR mode and /sys/kernel/debug/mt7921_sdr. Run with python3 -I.
import sys, numpy as np, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
out = sys.argv[1]; files = sys.argv[2:]
fig, axs = plt.subplots(len(files), 1, figsize=(10, 3.2*len(files)))
for ax, fn in zip(np.atleast_1d(axs), files):
    mhz, rate = fn.split('/')[-1][:-4].split('_'); fc, fs = float(mhz), float(rate)*1e6
    w = np.fromfile(fn, '<u4')[:int(fs*0.5)]
    i = (((w >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((w & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    x = (i + 1j*q).astype(np.complex64); N = 1024
    seg = x[:len(x)//N*N].reshape(-1, N) * np.hanning(N)
    P = np.abs(np.fft.fftshift(np.fft.fft(seg, axis=1), axes=1))**2
    f = fc + np.fft.fftshift(np.fft.fftfreq(N, 1/fs))/1e6
    ref = np.median(P)
    ax.plot(f, 10*np.log10(np.percentile(P, 10, axis=0)/ref), lw=.8, label='10th percentile (floor)')
    ax.plot(f, 10*np.log10(P.mean(0)/ref), lw=.8, label='mean')
    ax.plot(f, 10*np.log10(P.max(0)/ref), lw=.6, alpha=.7, label='max hold')
    ax.set_title(f'MT7922 {fc:g} MHz, {rate} MS/s, manual gain (0.5 s)'); ax.set_xlabel('MHz'); ax.set_ylabel('dB'); ax.grid(alpha=.3)
ax.legend(fontsize=8); fig.tight_layout(); fig.savefig(out, dpi=110)
