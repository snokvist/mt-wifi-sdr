# mt-wifi-sdr evidence: MT7921_SDR_TX_AHEAD, the delay from write() to the air, with NOTHING ON AIR (SDR mode up without SDR_TX, debugfs tx_dry=Y).
#   sudo python3 -I latdry.py long   5 MS/s, limit 4096, real-time writer: 5 minutes, then 5 more with every core busy at nice 19 (and a normal writer then, for comparison)
#   sudo python3 -I latdry.py        packets of 2 ms written as fast as write() takes them, so the queue is always as long as it may be
# The delay of a packet's last sample: the stream starts with a ring of silence (24576 samples), then everything written follows without a gap (gaps 0), so it
# goes out at start + (24576 + samples so far) / rate. Checked against when TX_STOP says the transmitter is off (three chunks of silence and the switch-off later).
import fcntl, importlib.util, os, struct, subprocess, sys, time
import numpy as np
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR_TX=1: not started')
open('/sys/kernel/debug/mt7921_sdr/tx_dry', 'w').write('Y')
if open('/sys/kernel/debug/mt7921_sdr/tx_dry').read().strip() != 'Y': sys.exit('not dry')
TUNE, START, STOP, AHEAD = 0x40085305, 0x4004530a, 0x8018530b, 0x4004530c; bad = 0; base = {}
ring = {5e6: 24576, 2.5e6: 18432, 1e6: 16384}      # what the driver keeps in the card
m = importlib.util.spec_from_file_location('t', os.path.dirname(os.path.abspath(__file__)) + '/../../tools/sdr_tx.py'); T = importlib.util.module_from_spec(m); m.loader.exec_module(T)
def empty(rate):
    """how long after the ring of silence TX_STOP returns when nothing was written: three chunks of silence and the switch-off"""
    fd = os.open('/dev/mt7921_sdr', os.O_RDWR); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5805000000)); fcntl.ioctl(fd, START, struct.pack('<I', int(rate))); t0 = time.monotonic()
    fcntl.ioctl(fd, STOP, bytearray(24), True); t = (time.monotonic() - t0) * 1e3 - 24576e3 / rate; os.close(fd); return t
def run(rate, ahead, rt, secs=3):
    global bad
    n = int(rate * .002); p = bytes(4 * n); true = 32768e6 / round(32768e6 / rate); D = []
    fd = os.open('/dev/mt7921_sdr', os.O_RDWR); fcntl.ioctl(fd, TUNE, struct.pack('<Q', 5805000000))
    if ahead is not None: fcntl.ioctl(fd, AHEAD, struct.pack('<I', ahead))
    fcntl.ioctl(fd, START, struct.pack('<I', int(rate))); t0 = time.monotonic(); cum = 0
    while cum < rate * secs: os.write(fd, p); cum += n; D.append(t0 + (24576 + cum) / true - time.monotonic())
    r = bytearray(24); fcntl.ioctl(fd, STOP, r, True); over = (time.monotonic() - t0 - (24576 + cum) / true) * 1e3; os.close(fd); s, end, gaps, late, low = struct.unpack('<QIIII', r)
    most = (262144 if ahead is None else ahead + n) / true + ring[rate] / true; d = np.array(D[len(D) // 4:]) * 1e3; ok = end == 1 and s == cum and d.max() < most * 1e3 + .3 and (gaps or abs(over - base[rate]) < 2048e3 / rate + .5) and not (gaps and (ahead is None or rt and ahead != 2048)); bad += not ok
    print(time.strftime('%T'), 'ok  ' if ok else 'FAIL', f'{rate / 1e6:g} MS/s, {"real-time" if rt else "normal"} writer, TX_AHEAD {"default" if ahead is None else ahead}: ' + ('delay not known with gaps' if gaps else f'delay median {np.median(d):.1f}, worst {d.max():.1f} ms') + f' (at most {most * 1e3:.1f}); end {end}, {gaps} gaps, {late} late, ring low {low}; off {over:.1f} ms after the computed end', flush=True); return end, gaps, d.max() if not gaps else None
print('load', open('/proc/loadavg').read().split()[0])
good = T.quiet_cpus(); os.sched_setaffinity(0, good); print('CPUs', good)     # the feeder gets them, too
for rate in (5e6, 2.5e6, 1e6): base[rate] = float(np.median([empty(rate) for _ in range(5)])); print(f'{rate / 1e6:g} MS/s, nothing written: off {base[rate]:.1f} ms after the ring')
def rtprio(on): os.sched_setscheduler(0, os.SCHED_FIFO if on else os.SCHED_OTHER, os.sched_param(40 if on else 0))      # below the feeder's 50
if sys.argv[1:] == ['long']:                                                # 10 s at a time: the PC's clock and the card's drift apart
    say = lambda n, R: print(f'== {n}: {len(R)} x 10 s, ends other than 1: {sum(e != 1 for e, _, _ in R)}, gaps {sum(g for _, g, _ in R)}, worst delay of the runs without gaps {max([w for *_, w in R if w is not None], default=-1):.1f} ms')
    rtprio(1); A = [run(5e6, 4096, 1, 10) for _ in range(30)]; rtprio(0); say('real-time writer, quiet PC', A)
    P = [subprocess.Popen([sys.executable, '-I', '-c', 'while 1: pass'], preexec_fn=lambda: (os.sched_setaffinity(0, range(os.cpu_count())), os.nice(19))) for _ in range(os.cpu_count())]
    try: time.sleep(1); rtprio(1); B = [run(5e6, 4096, 1, 10) for _ in range(30)]; rtprio(0); C = [run(5e6, 4096, 0, 10) for _ in range(3)]; rtprio(1); E = [run(2.5e6, 4096, 1, 10) for _ in range(6)]; F = [run(1e6, 4096, 1, 10) for _ in range(6)]; rtprio(0)
    finally: [p.kill() for p in P]; [p.wait() for p in P]
    say('real-time writer, every core busy', B); say('normal writer, every core busy', C); say('2.5 MS/s, real-time writer, every core busy', E); say('1 MS/s, the same', F); print('all pass' if not bad else f'{bad} FAILED'); sys.exit(bool(bad))
for rt in (0, 1):
    rtprio(rt)
    for rate in (5e6, 2.5e6, 1e6):
        for ahead in (None, 10000, 4096, 2048): run(rate, ahead, rt)
fd = os.open('/dev/mt7921_sdr', os.O_RDWR)
for v in (0, 2047, 262145):
    try: fcntl.ioctl(fd, AHEAD, struct.pack('<I', v)); bad += 1; print('FAIL', v, 'taken')
    except OSError as e: print(v, 'refused:', e.strerror)
os.close(fd); print('all pass' if not bad else f'{bad} FAILED'); sys.exit(bool(bad))
