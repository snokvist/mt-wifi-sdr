# MT7922 trial (FINDINGS.md). usage: sudo python3 -I cap_manual.py tools/sdr_check.py
# 1 s at 40 MS/s, 2412 MHz: manual gain (LNA 4, LPF 9, digital +12) against the PHY AGC.
import importlib.util, os, struct, fcntl, sys, numpy as np
spec = importlib.util.spec_from_file_location('sc', sys.argv[1]); sc = importlib.util.module_from_spec(spec); spec.loader.exec_module(sc)
fd = os.open(sc.DEV, os.O_RDONLY)
try:
    for g in ((1, 4, 9, 12), (0, 0, 0, 0)):
        fcntl.ioctl(fd, sc.START, struct.pack('<II', 40, 2412))
        fcntl.ioctl(fd, sc.GAIN, struct.pack('<IIIi', *g))
        sc.stream(fd, 0.3)
        bps, raw = sc.stream(fd, 1.0, keep=160 << 20)
        sc.stop(fd)
        w = np.frombuffer(raw, '<u4'); z = (w == 0).astype(np.int8)
        d = np.diff(np.concatenate(([0], z, [0]))); L = np.flatnonzero(d == -1) - np.flatnonzero(d == 1)
        x = sc.iq(raw)
        print(f'gain {g}: {len(w)} words, zero words {z.sum()}, runs>=16 {(L>=16).sum()}, rms {np.sqrt(np.mean(np.abs(x.astype(np.complex64))**2)):.0f}, {sc.info(fd)}')
        found = {}
        for k in range(0, len(x), 2_000_000):
            for ch, n in sc.barker_channels(x[k:k+2_000_000], 40e6, 2412).items(): found[ch] = found.get(ch, 0) + n
        print(f'      802.11b windows by channel: {dict(sorted(found.items())) or "none"}')
finally:
    os.close(fd)
