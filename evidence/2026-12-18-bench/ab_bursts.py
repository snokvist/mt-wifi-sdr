import sys, numpy as np
sys.path.insert(0, '/home/snokvist/mt-wifi-sdr/evidence/2026-12-18-bench'); sys.path.insert(0,'/home/snokvist/mt-wifi-sdr/tools')
import tables_ab as T, os, fcntl, struct
theirs = T.author('/home/snokvist/mt-wifi-sdr/captures/bench/author_2g.h')
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, T.START, struct.pack('<II', 40, 2437)); fcntl.ioctl(fd, T.STOP)
ours = {k: T.rf(*k) for k in theirs}; diff = [k for k in theirs if theirs[k] != ours[k]]
try:
    for name, tab in (('ours', ours), ('author', theirs)):
        x, z = T.cap(fd, tab, diff, 1.0)
        p = (np.abs(x[:len(x)//40*40].reshape(-1, 40))**2).mean(1); fl = np.percentile(p, 10)
        on = p > 10*fl; d = np.diff(on.astype(np.int8)); s = np.flatnonzero(d == 1)+1; e = np.flatnonzero(d == -1)+1
        if len(e) and e[0] < s[0]: e = e[1:]
        m = min(len(s), len(e)); L = e[:m]-s[:m]; L = L[L >= 20]
        print(name, 'bursts>=20us', len(L), 'length pctl 10/50/90 us', np.percentile(L, [10, 50, 90]) if len(L) else '-')
        st = s[:m][(e[:m]-s[:m]) >= 20]; dd = np.diff(st)
        print('  start spacing pctl 10/50/90 us', np.percentile(dd, [10, 50, 90]) if len(dd) else '-')
        np.save(f'/home/snokvist/mt-wifi-sdr/captures/bench/ab-{name}.npy', x[:8_000_000])
finally:
    for k in diff: T.rf(*k, ours[k])
    os.close(fd)
