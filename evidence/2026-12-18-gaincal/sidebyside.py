# mt-wifi-sdr evidence (FINDINGS "Side-by-side with a weak carrier"). The RTL8812BU on bus 8 port 1 makes a weak carrier
# at 5805 MHz: wifi-sdr wsdr_txprobe lok, path A, RF gain 0, TX power 0, LO injection OFF, the LO-leak IDAC (RF 0x58,
# gated by 0xDF[4]) stepped from its calibrated null: the carrier is only the residual LO leak, tens of dB below the
# CW (whose injection saturated the other 8812BU at any gain). Owner OK 2026-12-18; radiated, channel 161, 9.5 s.
# The MT7922 (both chains, LNA/LPF given, 40 MS/s at 5800) takes a 0.1 s capture every ~0.2 s; the 8812BU on bus 1
# port 1 records the whole burst through wsdr::Receiver (20 MS/s gapped at 5800, gain given). Per IDAC step: each
# receiver's tone level and C/N0. Where the steps move both receivers alike, both are linear and their C/N0 compare.
# usage: sudo python3 -I sidebyside.py WIFI_SDR_DIR RXTEST OUTDIR LNA,LPF GAIN812 [STEPS e.g. 0,6,12,24]
import fcntl, json, os, struct, subprocess, sys, time
import numpy as np
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
WS, RXT, OUT = sys.argv[1:4]
LNA, LPF = map(int, sys.argv[4].split(','))
G812 = float(sys.argv[5])
DIS = [int(x) for x in (sys.argv[6] if len(sys.argv) > 6 else '0,6,12,24').split(',')]
TXP = os.path.join(WS, 'build', 'wsdr_txprobe')
FTX, FC, STEP_S = 5805.0, 5800, 2.0
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)


def measure(x, fs, n, foff, full):
    w = np.hanning(n); k = len(x) // n
    X = np.fft.fftshift(np.fft.fft(x[:k * n].reshape(k, n) * w, axis=1), axes=1)
    psd = (np.abs(X) ** 2).mean(0) / (fs * (w ** 2).sum())
    fr = np.fft.fftshift(np.fft.fftfreq(n, 1 / fs))
    sel = np.flatnonzero(np.abs(fr - foff) < 150e3); p = sel[np.argmax(psd[sel])]
    far = (np.abs(fr - fr[p]) > 300e3) & (np.abs(fr) > 300e3) & (np.abs(fr) < 0.4 * fs)
    n0 = np.median(psd[far]); tone = psd[p - 4:p + 5].sum() * fs / n - n0 * 9 * fs / n
    return 10 * np.log10(max(tone, 1e-12) / full ** 2), 10 * np.log10(n0 / full ** 2), 10 * np.log10(max(tone, 1e-12) / n0)


def mt_cap(secs=0.1):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, FC)); b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.02 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.02:
            b += r
    t = time.time() - secs / 2
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20):
        pass
    w = np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4'); res = []
    for j in (0, 1):
        v = w[j::2]
        i = (((v >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000; q = ((v & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
        res.append(measure(i + 1j * q, 40e6, 1 << 15, (FTX - FC) * 1e6, 8192)
                   + (np.count_nonzero(np.maximum(np.abs(i), np.abs(q)) >= 8100) / len(v) * 100,))
    return t, res


def s12(x):
    x = (x & 0xfff).astype(np.int32); return np.where(x >= 2048, x - 4096, x)


fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2)); fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, LNA, LPF, 0))
seq = os.path.join(OUT, 'lok.seq')
open(seq, 'w').write(''.join(f'{d} 0 0 {STEP_S * 1000:.0f}\n' for d in DIS))
prefix = os.path.join(OUT, f'rx812-g{G812:g}')
rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', '1', '--port', '1', '--freq', f'{FC}e6', '--rate', '2', '--gapped',
                       '--gain', str(G812), '--seconds', '22', '--rec', prefix, '--rec-format', 'u64'],
                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
tx = subprocess.Popen(['timeout', '-s', 'INT', '40', 'stdbuf', '-oL', TXP, 'lok', '--pid', '0xb812', '--bus', '8', '--port', '1',
                       '--channel', '161', '--gain', '0', '--tx-power', '0', '--lok-path', '0', '--lok-gate', '1',
                       '--lok-seq', seq, '--lok-reps', '1', '--seconds', str(STEP_S * len(DIS) + 0.5), '--wait-stdin'],
                      cwd=WS, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
import selectors
sel = selectors.DefaultSelector(); sel.register(rx.stdout, selectors.EVENT_READ, 'rx'); sel.register(tx.stdout, selectors.EVENT_READ, 'tx')
rx_ok = tx_ok = False; t0 = time.monotonic(); txl = []
while time.monotonic() - t0 < 15 and not (rx_ok and tx_ok):
    for key, _ in sel.select(0.5):
        ln = key.fileobj.readline()
        rx_ok |= key.data == 'rx' and '"streaming"' in ln
        if key.data == 'tx':
            txl.append(ln.strip()); tx_ok |= '"ready"' in ln
sel.unregister(rx.stdout)
caps = []
try:
    if not (rx_ok and tx_ok):
        print(f'not ready (rx {rx_ok}, tx {tx_ok}): {txl[-3:]}'); tx.stdin.close(); raise SystemExit(1)
    t_end_off = time.time() + 1.0
    while time.time() < t_end_off:                     # the carrier off: both receivers' own floor
        caps.append(mt_cap())
    t_req = time.time(); tx.stdin.write('g'); tx.stdin.flush()
    t_arm = None
    while time.time() - t_req < 5:
        ln = tx.stdout.readline(); txl.append(ln.strip())
        if '"armed"' in ln:
            t_arm = time.time(); armed = json.loads(ln); break
    if t_arm is None:
        print('TX did not arm:', txl[-3:]); raise SystemExit(1)
    while time.time() < t_arm + STEP_S * len(DIS):
        caps.append(mt_cap())
finally:
    rest = tx.communicate(timeout=45)[0] if tx.poll() is None else ''
    subprocess.run([TXP, 'reset', '--pid', '0xb812', '--bus', '8', '--port', '1'], cwd=WS, capture_output=True, timeout=15)
    rx.communicate(timeout=60)
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); os.close(fd)
print(f"TX lok: path 0, null I0 {armed['i0']} Q0 {armed['q0']}, rf58 {armed['rf58']}; MT7922 LNA {LNA} LPF {LPF}; 8812BU {G812:g} dB")
meta = json.load(open(prefix + '.json'))
idx = np.fromfile(prefix + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
w = np.fromfile(prefix + '.u64', '<u8'); nb = meta['bank_samples']; nk = min(len(idx), len(w) // nb)
w = w[:nk * nb].reshape(nk, nb); idx = idx[:nk]
wins = [('off', t_arm - 1.0, t_arm - 0.1)] + [(f'dI {d:+d}', t_arm + k * STEP_S + 0.3, t_arm + (k + 1) * STEP_S - 0.3) for k, d in enumerate(DIS)]
rows = []
for name, a, b in wins:
    mt = [c[1] for c in caps if a <= c[0] <= b]
    sel_b = np.flatnonzero((idx['t'] >= a) & (idx['t'] <= b) & ((idx['fl'] & 1) == 0))
    r = dict(step=name)
    for j in (0, 1):
        if mt:
            m = np.array([x[j] for x in mt]); r[f'mt{j}'] = [float(np.median(m[:, 0])), float(np.median(m[:, 1])), float(np.median(m[:, 2])), float(m[:, 3].max())]
    for pth, sh in (('A', 0), ('B', 24)):
        if len(sel_b):
            x = np.concatenate([s12(w[k] >> sh) + 1j * s12(w[k] >> (sh + 12)) for k in sel_b])
            fsp = np.count_nonzero(np.maximum(np.abs(x.real), np.abs(x.imag)) >= 2040) / len(x) * 100
            r[f'bu{pth}'] = list(map(float, measure(x, meta['sample_rate'], nb, FTX * 1e6 - meta['centre_hz'], 2048))) + [fsp]
    rows.append(r)
    f = lambda v: f'{v[0]:6.1f} dBFS C/N0 {v[2]:5.1f}' if v else '   -'
    print(f"{name:7s} | MT7922 ch0 {f(r.get('mt0'))} ch1 {f(r.get('mt1'))} | 8812BU A {f(r.get('buA'))} B {f(r.get('buB'))}"
          f" | N0 mt {r['mt0'][1]:.1f}/{r['mt1'][1]:.1f} bu {r['buA'][1]:.1f}/{r['buB'][1]:.1f} dBFS/Hz | FS% mt {r['mt0'][3]:.2f} bu {r['buA'][3]:.2f}", flush=True)
json.dump(dict(armed=armed, lna=LNA, lpf=LPF, g812=G812, rows=rows), open(prefix + '-sbs.json', 'w'), indent=1)
os.remove(prefix + '.u64')
