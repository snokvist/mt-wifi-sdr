# mt-wifi-sdr evidence (FINDINGS "6 GHz"). A radiated CW from the RTL8812BU on bus 8 port 1 (wifi-sdr
# wsdr_txprobe cw, path A, RF gain 0 and TX power 0, the lowest; owner OK 2026-12-18) received by the MT7922
# on both chains (chain 2, 40 MS/s each, manual gain 4,4,12), centre 5 MHz below the tone. Per channel: one
# capture with the CW on, one after it ends (adapter reset). Reports the tone's frequency and its level
# over the per-bin median, per chain, plus samples at full scale.
# usage: sudo python3 -I rx_tone.py WIFI_SDR_DIR LNA,LPF CH [CH...]   (CH: 161, 199 or 229 on the 5 GHz raster)
import fcntl, os, struct, subprocess, sys, time
import numpy as np
START, STOP, GAIN, CHAIN = 0x40085301, 0x5302, 0x40105304, 0x40045306
WS = sys.argv[1]
TXP = os.path.join(WS, 'build', 'wsdr_txprobe')
N = 1 << 16


def cap(fd, f, secs=2.0):
    fcntl.ioctl(fd, START, struct.pack('<II', 40, f))
    b = bytearray(); t0 = time.monotonic()
    while time.monotonic() - t0 < 0.3 + secs:
        r = os.read(fd, 4 << 20)
        if time.monotonic() - t0 > 0.3:
            b += r
    fcntl.ioctl(fd, STOP)
    while os.read(fd, 4 << 20):
        pass
    return np.frombuffer(bytes(b[:len(b) // 8 * 8]), '<u4')


def tone(w, f, ftx):
    out = []
    for j in (0, 1):
        v = w[j::2]
        i = (((v >> 16) & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
        q = ((v & 0x3fff) ^ 0x2000).astype(np.int32) - 0x2000
        x = (i + 1j * q)
        k = len(x) // N
        S = (np.abs(np.fft.fftshift(np.fft.fft(x[:k * N].reshape(k, N) * np.hanning(N), axis=1), axes=1)) ** 2).mean(0)
        fr = f + np.fft.fftshift(np.fft.fftfreq(N, 1 / 40e6)) / 1e6
        sel = np.flatnonzero(np.abs(fr - ftx) < 0.5)
        p = sel[np.argmax(S[sel])]
        fs = np.count_nonzero(np.maximum(np.abs(i), np.abs(q)) >= 8000) / len(v) * 100
        a2 = S[p] / np.hanning(N).sum() ** 2                  # tone power, LSB^2
        out.append(f'chain {j}: peak {fr[p]:.4f} MHz ({(fr[p] - ftx) * 1e3:+.1f} kHz) '
                   f'{10 * np.log10(a2 / 8192 ** 2):6.1f} dBFS, +{10 * np.log10(S[p] / np.median(S)):.1f} dB over '
                   f'the median bin, full scale {fs:.4f} %')
    return '; '.join(out)


def reset():
    subprocess.run([TXP, 'reset', '--pid', '0xb812', '--bus', '8', '--port', '1'], cwd=WS,
                   capture_output=True, timeout=15)


fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 2))
LNA, LPF = map(int, sys.argv[2].split(','))
fcntl.ioctl(fd, GAIN, struct.pack('<IIIi', 1, LNA, LPF, 12))
try:
    for ch in map(int, sys.argv[3:]):
        ftx = 5000 + 5 * ch
        f = ftx - 5
        cap(fd, f, 0.5)                                       # tune (band switch) before TX
        tx = subprocess.Popen(['timeout', '-s', 'INT', '12', 'stdbuf', '-oL', TXP, 'cw', '--pid', '0xb812', '--bus', '8',
                               '--port', '1', '--channel', str(ch), '--gain', '0', '--tx-power', '0',
                               '--seconds', '6'], cwd=WS, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True)
        armed = False
        t0 = time.monotonic()
        lines = []
        while time.monotonic() - t0 < 10:
            ln = tx.stdout.readline()
            if not ln:
                break
            lines.append(ln.strip())
            if '"armed"' in ln:
                armed = True
                break
        if not armed:
            tx.wait(timeout=15); reset()
            print(f'ch {ch}: TX did not arm: ' + ' | '.join(lines[-4:]), flush=True)
            continue
        time.sleep(0.5)
        w_on = cap(fd, f)
        rest = tx.communicate(timeout=15)[0]
        reset()
        w_off = cap(fd, f)
        print(f'LNA {LNA} LPF {LPF} ch {ch} {ftx} MHz, MT7922 at {f}: TX on : {tone(w_on, f, ftx)}', flush=True)
        print(f'LNA {LNA} LPF {LPF} ch {ch} {ftx} MHz, MT7922 at {f}: TX off: {tone(w_off, f, ftx)}', flush=True)
        print(f'    tx: {[l for l in lines if "session" in l][:1]} exit {tx.returncode}', flush=True)
finally:
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
    os.close(fd)
