import os, subprocess, sys, tempfile, shutil, numpy as np, time
sys.path.insert(0, os.path.expanduser('~/.cache/mt-tx/margin/tools')); import tx_null as N
for mhz in map(int, sys.argv[1:]):
    d = tempfile.mkdtemp(prefix='who-', dir='/dev/shm')
    try:
        subprocess.run([os.path.expanduser('~/dev/wifi-sdr/build/wsdr_rxtest'), '--pid', '0xb812', '--bus', '2', '--port', '1', '--freq', str(mhz * 1000000), '--rate', '2', '--gain', '0', '--seconds', '1.5', '--rec', d + '/r', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        r = N.Recording(d + '/r'); k = np.arange(5, r.n - 2, max(1, r.n // 600)); P = []; w = np.hanning(1024)
        for a in k: z = r.z(a, a + 1).ravel(); z = z[:len(z) // 1024 * 1024].reshape(-1, 1024); P.append(np.mean(abs(np.fft.fft(z * w, axis=1)) ** 2, 0) / 1024 / (w ** 2).sum())
        P = np.fft.fftshift(np.array(P), axes=1); f = np.fft.fftshift(np.fft.fftfreq(1024, 1 / N.FS)) / 1e6; m = 10 * np.log10(P.mean(0) + 1e-20); fl = np.median(m); tot = 10 * np.log10(P.sum(1)); hot = f[m > fl + 10]
        # by MHz: mean level
        b = [f'{m[(f >= x) & (f < x + 2)].max():.0f}' for x in range(-10, 10, 2)]
        print(f'{mhz} MHz: level median {np.median(tot):.0f}, 10 % {np.percentile(tot, 10):.0f}, 90 % {np.percentile(tot, 90):.0f} dBFS; strongest line {m.max():.0f} dB at {mhz + f[m.argmax()]:.3f} MHz; over the floor by 10 dB: {len(hot)} of 1024 bins {f"({mhz + hot.min():.2f} to {mhz + hot.max():.2f})" if len(hot) else ""}; by 2 MHz: {" ".join(b)}', flush=True)
    except Exception as e: print(mhz, 'failed', repr(e))
    finally: shutil.rmtree(d, ignore_errors=True)
