# MT7922 trial (FINDINGS.md). usage: sudo python3 -I cap.py tools/sdr_check.py OUTDIR
# 1.05 s at 40 MS/s on 2412/2437/2462 (PHY AGC); sdr_check's Barker detector over every 50 ms chunk.
import importlib.util, os, struct, fcntl, sys, numpy as np
spec = importlib.util.spec_from_file_location('sc', sys.argv[1]); sc = importlib.util.module_from_spec(spec); spec.loader.exec_module(sc)
out = sys.argv[2]
fd = os.open(sc.DEV, os.O_RDONLY)
try:
    for mhz in (2412, 2437, 2462):
        fcntl.ioctl(fd, sc.START, struct.pack('<II', 40, mhz))
        sc.stream(fd, 0.3)                       # settle
        bps, raw = sc.stream(fd, 1.2, keep=160 << 20)
        sc.stop(fd); st = sc.info(fd)
        open(f'{out}/cap40_{mhz}.bin', 'wb').write(raw)
        x = sc.iq(raw)
        z = np.count_nonzero(np.frombuffer(raw, '<u4') == 0)
        win = 40 * 40; nwin = len(x) // win
        p = (np.abs(x[:nwin*win] - x.mean())**2).reshape(nwin, win).mean(1)
        print(f'{mhz}: {bps/1e6:.1f} MB/s, {len(x)/40e6:.2f} s, zero words {z}, hot 40us windows {np.count_nonzero(p > 8*np.median(p))}, {st}')
        found = {}
        for k in range(0, len(x), 2_000_000):     # same detector, 400-window cap per 50 ms chunk
            for ch, n in sc.barker_channels(x[k:k+2_000_000], 40e6, mhz).items(): found[ch] = found.get(ch, 0) + n
        print(f'      802.11b windows by channel: {dict(sorted(found.items())) or "none"}')
finally:
    os.close(fd)
