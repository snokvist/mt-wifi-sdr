# mt-wifi-sdr evidence (FINDINGS "Gain calibration and a side-by-side"). A radiated CW from the RTL8812BU on bus 8
# port 1 (wifi-sdr wsdr_txprobe cw, path A, RF gain 0 and TX power 0, the lowest; owner OK 2026-12-18) as a fixed
# level: per channel, burst 1 steps the MT7922's LNA (LPF 0) and LPF (LNA 0) on the dual tap (both chains), burst 2
# its digital gain on tap 4 and tap 5 (LNA 0, LPF 0). The tone's level per step gives the gain table; C/N0 (tone
# over noise density, dB-Hz) per step says where the receiver's noise stops mattering. The other RTL8812BU (bus 1
# port 1, USB 2: 20 MS/s gapped, wsdr_rxtest through wsdr::Receiver) records the same tone at the same time, at
# GAIN1 dB in burst 1 and GAIN2 dB in burst 2: its C/N0 against the MT7922's, both paths. Before the TX arms, every
# receiver also takes the noise without the tone. Antennas and geometry differ: a real-use comparison, not NF.
# Bursts (9 s each, steps take ~0.45 s): lna (LNA 0..4, LPF 0), lpf (LPF 0..9, LNA 0), dig (tap 4 / tap 5 digital
# -24..+24, LNA 0, LPF 0); each starts and ends on the LNA 0 / LPF 0 reference, to show the TX level held.
# usage: sudo python3 -I gaincal.py WIFI_SDR_DIR TXPROBE ALLOWED OUTDIR CH:BURST:GAIN812 [...]
import fcntl, json, os, struct, subprocess, sys, time
import numpy as np
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
WS, TXP, ALLOWED, OUT = sys.argv[1:5]
RXT = os.path.join(WS, 'build', 'wsdr_rxtest')
CONF = os.path.join(WS, 'lab', 'test-setup.conf')
FS = 40e6
N = 1 << 15
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)


def cap(f, secs):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, f))
    b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.05 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.05:
            b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20):
        pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')


def iq14(v):
    i = (((v >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    q = ((v & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
    return i, q


def measure(x, fs, n, ftone_off, full):
    """x complex (counts); tone near ftone_off Hz from centre. Returns tone dBFS, N0 dBFS/Hz, C/N0 dB-Hz, %FS."""
    w = np.hanning(n)
    k = len(x) // n
    if k == 0:
        return None
    X = np.fft.fftshift(np.fft.fft(x[:k * n].reshape(k, n) * w, axis=1), axes=1)
    psd = (np.abs(X) ** 2).mean(0) / (fs * (w ** 2).sum())          # counts^2 / Hz
    fr = np.fft.fftshift(np.fft.fftfreq(n, 1 / fs))
    sel = np.flatnonzero(np.abs(fr - ftone_off) < 150e3)
    p = sel[np.argmax(psd[sel])]
    pk = slice(p - 4, p + 5)
    tone = psd[pk].sum() * fs / n
    far = (np.abs(fr - fr[p]) > 300e3) & (np.abs(fr) > 300e3) & (np.abs(fr) < 0.4 * fs)
    n0 = np.median(psd[far])
    tone_c = tone - n0 * 9 * fs / n
    return (10 * np.log10(max(tone_c, 1e-12) / full ** 2), 10 * np.log10(n0 / full ** 2),
            10 * np.log10(max(tone_c, 1e-12) / n0), fr[p])


def mt_steps(f, ftx, steps, log):
    rows = []
    for chain, lna, lpf, dig in steps:
        fcntl.ioctl(fd, CHAIN, struct.pack('<I', chain))
        fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, lna, lpf, dig))
        t = time.time()
        w = cap(f, 0.12)
        for j, v in ((0, w[0::2]), (1, w[1::2])) if chain == 2 else ((chain, w),):
            i, q = iq14(v)
            m = measure(i + 1j * q, FS, N, (ftx - f) * 1e6, 8192)
            fs_pct = np.count_nonzero(np.maximum(np.abs(i), np.abs(q)) >= 8100) / len(v) * 100
            r = dict(t=t, tap='dual' if chain == 2 else f'tap{4 + chain}', chain=j, lna=lna, lpf=lpf, dig=dig,
                     tone_dbfs=m[0], n0_dbfs_hz=m[1], cn0=m[2], tone_off_hz=m[3], fullscale_pct=fs_pct)
            rows.append(r)
            print(f"  {r['tap']:4s} chain {j} LNA {lna} LPF {lpf} dig {dig:+3d}: tone {m[0]:6.1f} dBFS, N0 {m[1]:7.1f} "
                  f"dBFS/Hz, C/N0 {m[2]:5.1f} dB-Hz, FS {fs_pct:.3f} %", flush=True)
    log.extend(rows)
    return rows


def rx812(prefix, ftx, t_on, t_off):
    meta = json.load(open(prefix + '.json'))
    idx = np.fromfile(prefix + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'),
                                                  ('fl', '<u4'), ('z', '<u4')])
    w = np.fromfile(prefix + '.u64', '<u8')
    nb = meta['bank_samples']
    fs, fc = meta['sample_rate'], meta['centre_hz']
    out = {}
    for name, t_lo, t_hi in (('off', 0, t_on - 0.1), ('on', t_on + 0.3, t_off - 0.3)):
        b = np.flatnonzero((idx['t'] >= t_lo) & (idx['t'] + nb / fs <= t_hi) & ((idx['fl'] & 1) == 0))
        res = []
        for path, sh in (('A', 0), ('B', 24)):
            def s12(x):
                x = (x & 0xfff).astype(np.int32)
                return np.where(x >= 2048, x - 4096, x)
            x = np.concatenate([s12(w[k * nb:(k + 1) * nb] >> sh) + 1j * s12(w[k * nb:(k + 1) * nb] >> (sh + 12))
                                for k in b]) if len(b) else np.zeros(0)
            m = measure(x, fs, nb, ftx * 1e6 - fc, 2048) if len(x) else None
            fsp = (np.count_nonzero(np.maximum(np.abs(x.real), np.abs(x.imag)) >= 2040) / len(x) * 100) if len(x) else 0
            res.append((path, m, fsp))
        out[name] = (len(b), res)
    return meta, out


def burst(ch, gain812, steps, tag, log, summ):
    ftx = 5000 + 5 * ch
    f = ftx - 5
    prefix = os.path.join(OUT, f'rx812-ch{ch}-{tag}')
    cap(f, 0.3)                                            # tune (band switch) before anything transmits
    rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', '1', '--port', '1', '--freq', f'{f}e6', '--rate', '2',
                           '--gapped', '--gain', str(gain812), '--seconds', '16', '--rec', prefix, '--rec-format',
                           'u64'], cwd=WS, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tx = subprocess.Popen(['timeout', '-s', 'INT', '30', 'stdbuf', '-oL', TXP, 'cw', '--pid', '0xb812', '--bus', '8',
                           '--port', '1', '--channel', str(ch), '--gain', '0', '--tx-power', '0', '--seconds', '9',
                           '--wait-stdin', '--conf', CONF, '--allowed', ALLOWED], cwd=WS, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = time.monotonic(); rx_ok = tx_ok = False
    import selectors
    sel = selectors.DefaultSelector()
    sel.register(rx.stdout, selectors.EVENT_READ, 'rx'); sel.register(tx.stdout, selectors.EVENT_READ, 'tx')
    txlines = []
    while time.monotonic() - t0 < 14 and not (rx_ok and tx_ok):
        for key, _ in sel.select(0.5):
            ln = key.fileobj.readline()
            if key.data == 'rx' and '"streaming"' in ln:
                rx_ok = True
            if key.data == 'tx':
                txlines.append(ln.strip())
                tx_ok |= '"ready"' in ln
    if not (rx_ok and tx_ok):
        print(f'ch {ch} {tag}: not ready (rx {rx_ok}, tx {tx_ok}): {txlines[-3:]}', flush=True)
        tx.stdin.close(); tx.wait(timeout=35); rx.wait(timeout=30)
        return
    sel.unregister(rx.stdout)
    print(f'ch {ch} {ftx} MHz {tag}: MT7922 at {f}, 8812BU RX at {f} MHz {gain812:g} dB; TX off:', flush=True)
    off = mt_steps(f, ftx, steps[:1], [])
    for r in off:
        r['phase'] = 'off'
    log.extend(off)
    time.sleep(0.3)
    t_on = time.time()
    tx.stdin.write('g'); tx.stdin.flush()
    armed = False
    while time.time() - t_on < 3:
        ln = tx.stdout.readline()
        txlines.append(ln.strip())
        if '"armed"' in ln:
            armed = True; break
    t_on = time.time()
    if not armed:
        print(f'ch {ch} {tag}: TX did not arm: {txlines[-3:]}', flush=True)
    else:
        print(f'  TX armed', flush=True)
        on = mt_steps(f, ftx, steps, [])
        for r in on:
            r['phase'] = 'on'
        log.extend(on)
    rest = tx.communicate(timeout=35)[0]
    t_off = time.time()
    subprocess.run([TXP, 'reset', '--pid', '0xb812', '--bus', '8', '--port', '1'], cwd=WS, capture_output=True,
                   timeout=15)
    rxout = rx.communicate(timeout=40)[0]
    if not armed:
        return
    meta, o = rx812(prefix, ftx, t_on, t_off)
    for name in ('off', 'on'):
        nbk, res = o[name]
        for path, m, fsp in res:
            if m:
                print(f'  8812BU path {path} TX {name:3s} ({nbk} banks): tone {m[0]:6.1f} dBFS, N0 {m[1]:7.1f} dBFS/Hz, '
                      f'C/N0 {m[2]:5.1f} dB-Hz, FS {fsp:.3f} %', flush=True)
                log.append(dict(tap='8812bu', chain=path, gain_db=gain812, phase=name, banks=nbk, tone_dbfs=m[0],
                                n0_dbfs_hz=m[1], cn0=m[2], fullscale_pct=fsp, ch=ch, tag=tag))
    for e in log:
        e.setdefault('ch', ch); e.setdefault('tag', tag)
    for fn in (prefix + '.u64',):
        os.remove(fn)


log = []
try:
    ref = [(2, 0, 0, 0)]
    LAD = dict(lna=ref + [(2, l, 0, 0) for l in range(5)] + ref,
               lpf=ref + [(2, 0, p, 0) for p in range(10)] + ref,
               dig=ref + [(c, 0, 0, d) for c in (0, 1) for d in range(-24, 25, 8)] + ref)
    for spec in sys.argv[5:]:
        ch, b, g = spec.split(':')
        burst(int(ch), float(g), LAD[b], f'{b}-g{g}', log, None)
finally:
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
    fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, 4, 4, 12))
    os.close(fd)
    json.dump(log, open(os.path.join(OUT, 'gaincal.json'), 'w'), indent=0, default=float)
