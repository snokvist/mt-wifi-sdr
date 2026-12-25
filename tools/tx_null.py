#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Take the carrier off the MT7922's transmit signal: measure what is left of it and give the driver the correction (MT7921_SDR_TX_NULL).
TRANSMITS a tone for 1 s, then 0.4 s to check it; owner-approved tests only. SDR mode must be up with SDR_TX=1. The best value changes
from one start of SDR mode to the next, so run it after each. The driver keeps it until sdr-down.
It is right only where the receiver stands: elsewhere 3 to 4 steps were left (2026-12-25).

usage: tx_null.py RXTEST USB_BUS [--port P] [--mhz MHZ] [--gain GAIN] [--rxgain DB] [--dir DIR]     needs numpy
       tx_null.py --sim                                                                              only the arithmetic, nothing is sent
RXTEST: wsdr_rxtest of wifi-sdr, which records with an RTL8812BU on USB_BUS, 5 MHz below MHZ (default 5805). DIR: for the recording, up to
2 GB, deleted afterwards. Take the 8812bu lock first. Nothing is sent if somebody else is on the channel for more than 5 % of the 0.8 s before.

How: 1 MHz beside the carrier runs a tone; to it 0, +16, -16 DAC steps in I and +16, -16 in Q are added, a fifth of a second each. The carrier's five powers
against the tone's give the two parts of what is left, to about half a step (the reading varies by 1 dB within a tone).
"""
import argparse, fcntl, os, shutil, signal, struct, subprocess, sys, tempfile, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sdr_tx as T
TX_NULL = 0x4004530d
FS, NB, STEP, OFF = 20e6, 8192, 16, 5e6          # the receiver's rate and block, the offsets in DAC steps, carrier - receiver
DT = [('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')]
db = lambda p: 10 * np.log10(np.maximum(p, 1e-15))


class Recording:
    """wsdr_rxtest --rec-format u64, also while it grows"""
    def __init__(s, path): s.ix = np.fromfile(path + '.banks', DT); s.w = np.memmap(path + '.u64', '<u8', mode='r'); s.n = min(len(s.ix), len(s.w) // NB); s.t = s.ix['t'][:s.n]
    def z(s, i, j):
        x = np.asarray(s.w[i * NB:j * NB]); part = lambda x: ((x & 0xfff).astype(np.int32) ^ 0x800) - 0x800
        return (part(x) + 1j * part(x >> 12)).astype(np.complex64) / 2048


def level(r, i, j, step=1, width=1.6e6):
    """dBFS within WIDTH of the carrier, block by block"""
    w = np.hanning(NB); f = np.fft.fftfreq(NB, 1 / FS) - OFF; z = np.stack([r.z(k, k + 1) for k in range(i, j, step)])
    p = abs(np.fft.fft((z - z.mean(1, keepdims=True)) * w, axis=1)) ** 2 / w.sum() ** 2; return db(p[:, abs(f) < width].sum(1) / 1.5)


def busy(r, i, j, rxgain=0):
    """Why the channel, 4.5 MHz to either side, isn't free in blocks I to J, or None. At 0 dB of gain an 8812BU's own noise there is at -65 to -67 dBFS; an analog
    video transmitter lifted it to -39 (2026-12-25). Short traffic of others on up to 5 % of the time is let pass."""
    if j - i < .3 * FS / NB: return 'too little received'
    if (np.diff(r.ix['seq'][i:j].astype(np.int64)) != 1).any() or r.ix['fl'][i:j].any(): return 'the receiver loses samples'
    a = level(r, i, j, 3, 4.5e6); floor = np.percentile(a, 5); share = float((a > floor + 10).mean())
    if not -80 < floor - rxgain: return f'the receiver hears nothing at all ({floor:.0f} dBFS)'
    if floor - rxgain > -60: return f'somebody is there all the time ({floor:.0f} dBFS)'
    if share > .05: return f'somebody is there {100 * share:.0f} % of the time'


def line(r, i, j):
    """dBFS of the strongest line within 60 kHz of the carrier, blocks I to J. A transmitter that was not switched off properly leaves a weak one there, which
    busy() doesn't see. The card's own receiver can too, so compare with before sending: 6 dB more is a carrier left on."""
    w = np.hanning(NB); f = np.fft.fftfreq(NB, 1 / FS) - OFF; m = abs(f) < 60e3; z = np.stack([r.z(k, k + 1) for k in range(i, j, 4)])
    return float(np.median(db(abs(np.fft.fft((z - z.mean(1, keepdims=True)) * w, axis=1)[:, m]).max(1) ** 2 / w.sum() ** 2)))


def tone(rate, parts, q_gain, secs=.2):
    """int16 I, Q: a tone at +1 MHz, 0.3 of full scale, with PARTS (DAC steps, complex) added one after the other"""
    n = int(rate * secs); t = np.arange(n * len(parts)) / rate; x = .3 * 32767 * np.exp(2e6j * np.pi * t) + 64 * np.repeat(parts, n)
    return np.round(np.stack([x.real, x.imag / q_gain], 1)).astype('<i2').tobytes()          # (the driver multiplies Q with Q_GAIN)


def carrier(z):
    """Power of the carrier against the tone 1 MHz above it"""
    n = len(z); F = np.fft.fft(z * np.hanning(n)); f = np.fft.fftfreq(n, 1 / FS); k = np.flatnonzero(abs(f - OFF - 1e6) < 150e3); k = k[abs(F[k]).argmax()]
    return (abs(F[abs(f - f[k] + 1e6) < 300]).max() / abs(F[k])) ** 2


def solve(P):
    """Powers with 0, +I, -I, +Q, -Q -> what is left (I, Q) in DAC steps, and its size by the first power alone. Power = g |rest + offset|^2"""
    g = (P[1] + P[2] + P[3] + P[4] - 4 * P[0]) / 4 / STEP ** 2
    if not g > 0: raise RuntimeError(f'the powers make no sense: {db(np.array(P)).round(1)}')
    return (P[1] - P[2]) / 4 / STEP / g, (P[3] - P[4]) / 4 / STEP / g, float(np.sqrt(P[0] / g))


def measure(r, t0, parts, secs=.2):
    """The carrier's power in each part of a burst that began after t0. Median of 9 pieces of 26 ms"""
    i = np.searchsorted(r.t, t0); a = level(r, i, r.n, 4); on = i + 4 * np.flatnonzero(a > np.median(a[:8]) + 15) if len(a) > 8 else []
    if len(on) * 4 < .9 * parts * secs * FS / NB: raise RuntimeError('the tone was not received')
    out = []; bank = secs * FS / NB
    for k in range(parts): a0 = on[0] + int((k + .12) * bank); out.append(float(np.median([carrier(r.z(a0 + m * 40, a0 + m * 40 + 64).ravel()) for m in range(9)])))
    return out


def sim():
    rng = np.random.default_rng(1); worst = 0
    for left in (0, 8 - 3j, -.6 + 8j, 25 + 20j, .3 + .2j):
        P = []
        for o in STEP * np.array([0, 1, -1, 1j, -1j]):
            t = np.arange(64 * NB) / FS; z = (.02 * np.exp(2j * np.pi * (OFF + 1e6 + 700) * t) + .02 / (.3 * 512) * (left + o) * np.exp(2j * np.pi * (OFF + 700) * t + .7j) + .003 * (rng.normal(size=len(t)) + 1j * rng.normal(size=len(t)))); P.append(carrier(z))
        i, q, size = solve(P); e = abs(i + 1j * q - left); worst = max(worst, e); print(f'left {left:.1f}: found {i:+.2f} {q:+.2f}, size {size:.2f} (off by {e:.2f} steps)')
    x = np.frombuffer(tone(5e6, [0, STEP], 1), '<i2'); print('tone', len(x) // 2, 'samples, highest', abs(x.astype(int)).max()); return worst < .2


def main():
    a = argparse.ArgumentParser(usage=__doc__.replace('%', '%%'), add_help=False); a.add_argument('rxtest'); a.add_argument('bus'); a.add_argument('--port', default='1'); a.add_argument('--mhz', type=int, default=5805)
    a.add_argument('--gain', type=int, default=0); a.add_argument('--rxgain', default='0'); a.add_argument('--dir'); o = a.parse_args(); rate = 5e6; qg = (15729 if o.mhz > 3000 else 16938) / 16384
    out = tempfile.mkdtemp(prefix='tx_null-', dir=o.dir or os.path.expanduser('~/.cache')); path = out + '/rx'; say = lambda *s: print(*s, flush=True); rx = None

    def null(i, q):
        fd = os.open('/dev/mt7921_sdr', os.O_RDWR)
        try: fcntl.ioctl(fd, T.TUNE, struct.pack('<Q', o.mhz * 1000000)); fcntl.ioctl(fd, TX_NULL, struct.pack('<hh', round(64 * i), round(64 * q)))
        finally: os.close(fd)

    def wait(t):
        end = time.time() + 5
        while time.time() < end:
            try:
                r = Recording(path)
                if r.n and r.t[-1] > t: return r
            except (OSError, ValueError): pass
            if rx.poll() is not None: break
            time.sleep(.05)
        raise RuntimeError('the receiver does not run: ' + open(out + '/log').read()[-300:])

    def send(parts):
        t0 = time.time(); r = T.stream([tone(rate, parts, qg)], rate, o.gain, mhz=o.mhz); t1 = time.time()
        if r['end'] != 1 or r['errno'] or r['cuts'] or r['gaps']: raise RuntimeError(f'not sent as it should be: {r}')
        return measure(wait(t1 + .1), t0, len(parts))
    ok = touched = False; first = []
    try:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped'))
        if len(os.sched_getaffinity(0)) == os.cpu_count(): os.sched_setaffinity(0, T.quiet_cpus())
        with open(out + '/log', 'w') as f: rx = subprocess.Popen([o.rxtest, '--pid', '0xb812', '--bus', o.bus, '--port', o.port, '--freq', str(int(o.mhz * 1e6 - OFF)), '--rate', '2', '--gain', o.rxgain, '--seconds', '15', '--rec', path, '--rec-format', 'u64'], stdout=f, stderr=subprocess.STDOUT)
        def check(when):
            t = time.time(); r = wait(t + .8); i, j = np.searchsorted(r.t, [t, t + .8]); why = busy(r, i, j, float(o.rxgain)); l = line(r, i, j)
            if first and not why and l > first[0] + 6: why = f'a carrier is left, {l - first[0]:.0f} dB over before'
            first.append(l); say(f'{o.mhz} MHz {when}: {why or "quiet"}, strongest line at the carrier {l:.0f} dBFS'); return why
        wait(time.time())
        if check('before'): raise RuntimeError('nothing sent')
        touched = True; null(0, 0)
        P = send(STEP * np.array([0, 1, -1, 1j, -1j])); i, q, size = solve(P); say(f'carrier against the tone: {db(np.array(P)).round(1)} dB; left: I {i:+.2f}, Q {q:+.2f} DAC steps')
        if max(abs(i), abs(q)) > 40 or abs(size - np.hypot(i, q)) > 2: raise RuntimeError(f'the calibration makes no sense ({size:.1f} by the first power alone)')
        null(-i, -q); p = send(np.zeros(2)); say(f'after the correction: {db(np.array(p)).round(1)} dB, {db(P[0] / np.mean(p)):.1f} dB lower')
        if np.mean(p) > max(P[0], 10 ** -4.5): raise RuntimeError('the correction made it worse')
        if check('afterwards') and check('again'): raise RuntimeError('is the transmitter off? If in doubt: tools/sdr-down.sh')
        ok = True
        say(f'correction set: I {-i:+.2f}, Q {-q:+.2f} DAC steps')
    except (RuntimeError, OSError) as e: say(f'tx_null.py: {e}')
    finally:            # Ctrl-C and SIGTERM too
        if touched and not ok:
            try: null(0, 0); say('no correction set')
            except OSError as e: say(f'an unchecked correction may still be set: {e}')
        if rx and rx.poll() is None:
            rx.send_signal(signal.SIGINT)
            try: rx.wait(5)
            except subprocess.TimeoutExpired: rx.kill(); rx.wait()
        shutil.rmtree(out, ignore_errors=True)
    sys.exit(not ok)


if __name__ == '__main__': sys.exit(not sim()) if sys.argv[1:] == ['--sim'] else main()
