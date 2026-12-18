# mt-wifi-sdr evidence (FINDINGS "TX"). One lowest-power CW burst from the MT7922's tone generator, in SDR mode.
# Owner OK 2026-12-18: radiated, 5805 MHz (channel 161) only, bursts <= 8 s, chain 0, lowest power.
# The PHY writes are the vendor firmware's TxTone sequence as github.com/n0p/mt7921-re decompiled it (MT7921,
# unverified there); every register's value from before is read first and written back, in reverse order, when the
# burst ends, on SIGINT/SIGTERM, on any error, and from a SIGALRM backstop (the driver's undo log also restores them
# at sdr-down). The synthesizer is tuned to 5805 MHz before the tone (TUNE, no receive stream).
# usage: sudo python3 -I mt_tone.py [--dc I,Q] [--power P] [--hold S] [--extra NAME,...]
#   --dc: the tone's DC I/Q word, 12-bit signed each (default 64,64: ~24 dB under the vendor's 1024)
#   --power: tone power field 0x83x0c508 [23:16] (default 0); --hold: seconds, at most 8
#   --extra contitx: also the ContiTx block (0x830ac0xx / 0x8308b0xx) mt7921-re's contitx.sh writes
import argparse, fcntl, os, signal, struct, sys, time
START, STOP, TUNE, CHAIN = 0x40085301, 0x5302, 0x40085305, 0x40045306
FREQ_MHZ = 5805                      # the only frequency this tool transmits on
PHY = '/sys/kernel/debug/mt7921_sdr/phy'
ap = argparse.ArgumentParser()
ap.add_argument('--dc', default='64,64')
ap.add_argument('--power', type=int, default=0)
ap.add_argument('--hold', type=float, default=4.0)
ap.add_argument('--extra', default='')
ap.add_argument('--dry-run', action='store_true')
ap.add_argument('--chain0-only', action='store_true', help='leave out every chain-1 write (0x8301xxxx, 0x8309xxxx)')
ap.add_argument('--dac', default='', help='STEP AMP I0 Q0 PERIOD COUNT: the program plays it (debugfs dac) for the hold')
ap.add_argument('--play', default='', help='host-fed samples (debugfs play) for the hold: ssb:F or fm:FC:FM:DEV (Hz)')
ap.add_argument('--play-rate', type=float, default=1e6)
ap.add_argument('--play-clock', choices=('timer', 'cycles', 'dram', 'loop'), default='timer', help='pace on the 1 MHz TIMER or the 128 MHz cycle counter')
ap.add_argument('--play-npy', default='', help='play this .npy of ready DC words instead of --play (needs --play x)')
ap.add_argument('--play-amp', type=int, default=512)
ap.add_argument('--dc-seq', default='', help='during the hold, write these DC words in turn ("I,Q;I,Q;..."), --dc-step s each')
ap.add_argument('--dc-step', type=float, default=0.5)
ap.add_argument('--poll', type=float, default=0, help='read the synthesizer (port 1 0xdac, 0xd7c, 0xc68) every POLL s')
ap.add_argument('--reload', action='store_true', help='at each poll, also re-load the 5805 MHz synthesizer word (0xc68 LOAD)')
ap.add_argument('--revive', type=float, default=0, help='every S seconds repeat one step of the start, in turn: which one brings a carrier back that went off?')
ap.add_argument('--rearm', type=int, default=16, help='dram, loop: the program re-arms the TX path every so many blocks of 4096 samples (0: never)')
ap.add_argument('--no-rt', action='store_true', help='feed the samples at normal priority on any CPU')
ap.add_argument('--no-check', action='store_true', help='play even if the TX path has gone off before playing')
ap.add_argument('--d4', choices=('ours', 'vendor'), default='ours', help='0x830ad4d0/d8 as written since the first tone, or as read in the vendor test mode')
ap.add_argument('--watch', default='', help='DIR: watch the carrier live in DIR/bus8.u64 (8812BU recording); when it goes off, dump registers and try remedies')
a = ap.parse_args()
if not 0 < a.hold <= 8:
    sys.exit('hold must be in (0, 8] s')
di, dq = map(int, a.dc.split(','))
if max(abs(di), abs(dq)) > 2047 or not 0 <= a.power <= 255:
    sys.exit('dc must be 12-bit signed, power 0..255')
dcw = (di & 0xfff) | ((dq & 0xfff) << 16)


def rd(addr):
    with open(PHY, 'w') as f:
        f.write(f'{addr:x} 0 0')
    return int(open(PHY).read().split()[1], 16)


RF = '/sys/kernel/debug/mt7921_sdr/rf'
WORD = round(FREQ_MHZ * 1e6 * 2 ** 21 / 100e6)                 # 5 GHz law: f * 2^21 / 100 MHz


def rfrd(reg):
    with open(RF, 'w') as f:
        f.write(f'1 {reg:x}')
    return int(open(RF).read().split()[1], 16)


def wr(addr, clear, set_):
    if a.dry_run:
        print(f'  would write {addr:08x} clear {clear:08x} set {set_:08x}')
        return
    with open(PHY, 'w') as f:
        f.write(f'{addr:x} {clear:x} {set_:x}')


# (addr, clear, set) in the vendor's order; chain 0 only (mask 1): chain 1's d008 stays at its "not in mask" value
SEQ = [
    (0x8300c000, 0xffffffff, 0x00274027), (0x8301c000, 0xffffffff, 0x00274027),
    (0x830ad4d0, 0xffffffff, 1 << 24 | 0x101f1f01), (0x830ad4d8, 0xffffffff, 1 << 24 | 0x101f1f00),
    (0x8300c508, 0x00ff0000, 0x80008000 | a.power << 16), (0x8301c508, 0x00ff0000, 0x80008000 | a.power << 16),
    (0x8308fc08, 0xffffffff, dcw),
    (0x8308fc0c, 0xffffffff, 0x10122),
    (0x8308fc00, 0xffffffff, 1 << 31 | 1 << 23 | 3 << 16),        # on, FREQ 0 (bin 0), not yet GO
    (0x8300d008, 0xffff, 0x1dd0), (0x8301d008, 0xffff, 0x1d90),
    (0x83080004, 0xffffffff, 0xffffff), (0x83080008, 0xffffffff, 0xffffff),
    (0x83090004, 0xffffffff, 0xffffff), (0x83090008, 0xffffffff, 0xffffff),
    (0x8308fc20, 0xffffffff, 1), (0x8309fc20, 0xffffffff, 1),
    (0x8308fc0c, 0, 1), (0x8308fc0c, 1, 0),                          # load pulse
    (0x8308fc00, 0, 1 << 30),                                         # GO
]
if 'contitx' in a.extra.split(','):
    SEQ = [(0x830ac004, 0xffffffff, 0x16011400), (0x8308b000, 0xffffffff, 0x44000000), (0x830ac058, 0xffffffff, 1),
           (0x8308b004, 0xffffffff, 0x30000000), (0x830ac054, 0xffffffff, 0x10)] + SEQ
if a.chain0_only:
    SEQ = [x for x in SEQ if (x[0] >> 16) not in (0x8301, 0x8309)]
if a.d4 == 'vendor':
    SEQ = [(x[0], x[1], {0x830ad4d0: 0x131f1f01, 0x830ad4d8: 0x101f1f00}.get(x[0], x[2])) for x in SEQ]
addrs = list(dict.fromkeys(x[0] for x in SEQ))
RST = 0x83080014

restored = False
before = {}


def restore(*_):
    global restored
    if restored:
        return
    restored = True
    signal.alarm(0)
    for ad in reversed(addrs):
        if ad in before:
            wr(ad, 0xffffffff, before[ad])
    # The writes alone leave the TX path on (a carrier 40-55 dB under the tone until sdr-down): pulse the PHY's
    # RST_CTRL as mt7921-re's ContiTx stop writes it, then put its value back (leak_actions.py: 'rst0').
    if RST in before:
        wr(RST, 0xffffffff, 0x38048)
        wr(RST, 0xffffffff, before[RST])
    bad = [f'{ad:08x}' for ad in addrs + [RST] if ad in before and not a.dry_run and rd(ad) != before[ad]]
    print(f'{time.time():.3f} restored {len(before)} registers, RST_CTRL pulsed' + (f', MISMATCH {bad}' if bad else ''), flush=True)


def ensure_on():
    # Now and then the PHY switches the tone's TX path off by itself (FINDINGS "TX"); the A-die's 0x1a4 (port 1) then reads 1d4
    # instead of 1f4. Re-arming it here can fail for a while; a complete stop and start has always worked.
    v, n = rfrd(0x1a4), int(os.environ.get('MT_TRY', 0))
    print(f'{time.time():.3f} TX status {v:08x}, full restarts so far {n}', flush=True)
    if v & 1 << 5 or a.no_check:
        return
    restore()
    if n >= 4:
        raise SystemExit('the TX path does not stay on')
    os.execve(sys.executable, [sys.executable, '-I', os.path.abspath(__file__), *sys.argv[1:]], dict(os.environ, MT_TRY=str(n + 1)))


def stop(signum, _):
    restore()
    sys.exit(f'signal {signum}: stopped')


fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0))
# Tune the synthesizer to 5805 MHz, without a receive stream: one of those killed the card's WF bus (2026-12-18, s13/)
fcntl.ioctl(fd, TUNE, struct.pack('<Q', FREQ_MHZ * 1000000))
os.close(fd)
for ad in addrs + [RST]:
    before[ad] = rd(ad)
print('before: ' + ' '.join(f'{ad:08x}={v:08x}' for ad, v in before.items()), flush=True)
signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGALRM, stop)
signal.alarm(int(a.hold) + 3)                                     # backstop
try:
    for ad, c, s in SEQ:
        wr(ad, c, s)
    t_on = time.time()
    print(f'{t_on:.3f} tone on: dc {di},{dq} power {a.power} at {FREQ_MHZ} MHz, extra {a.extra or "none"}; '
          f'fc00 {rd(0x8308fc00):08x} fc08 {rd(0x8308fc08):08x} d008 {rd(0x8300d008):08x}', flush=True)
    if a.play and not a.dry_run:
        import numpy as np
        if a.play_clock == 'timer' and round(256e6 / a.play_rate) % 256:
            print(f'note: {a.play_rate:g} S/s is not 1 MHz/n: the 1 MHz timer releases samples in uneven steps', flush=True)
        n = int(a.play_rate * a.hold)
        t = np.arange(n) / a.play_rate
        kind, *par = a.play.split(':')
        if a.play_npy:
            words = np.load(a.play_npy).astype('<u4')[:n]
            n = len(words)
        elif kind == 'ssb':
            ph = 2 * np.pi * float(par[0]) * t
        elif kind == 'fm':
            fc, fm, dev = map(float, par)
            ph = 2 * np.pi * fc * t + dev / fm * np.sin(2 * np.pi * fm * t)
        else:
            raise SystemExit('play: ssb:F or fm:FC:FM:DEV')
        if not a.play_npy:
            i = np.round(di + a.play_amp * np.cos(ph)).astype(np.int64)
            q = np.round(dq + a.play_amp * np.sin(ph)).astype(np.int64)
            if max(np.abs(i).max(), np.abs(q).max()) > 2047:
                raise SystemExit('play: samples exceed 12 bits')
            words = ((i & 0xfff) | (q & 0xfff) << 16).astype('<u4')
        if a.play_clock == 'loop':                            # one data RAM ring, repeated: no transfers while it plays
            words = words[:24576]
        if a.play_clock != 'timer':                           # dram: ring in data RAM, filled by the PDA
            hdr = np.array([{'cycles': 0x43594c50, 'dram': 0x44594c50, 'loop': 0x4c594c50}[a.play_clock], round(128e6 * 256 / a.play_rate), int(a.hold * 1e6) + 100000, dcw], '<u4')
        else:
            hdr = np.array([0x59414c50, round(256e6 / a.play_rate), int(a.hold * 1e6) + 100000, dcw], '<u4')
        if a.play_clock in ('dram', 'loop'):
            open('/sys/kernel/debug/mt7921_sdr/dplay_rearm', 'w').write(str(a.rearm))
        if not a.no_rt:
            import subprocess
            cpu = int(subprocess.run([sys.executable, '-I', os.path.dirname(os.path.abspath(__file__)) + '/quiet_cpu.py'], capture_output=True, text=True, check=True).stdout.split()[0])
            os.sched_setaffinity(0, {cpu}); print(f'feeder on cpu {cpu}', flush=True)
        ensure_on()
        t0 = time.time()
        fdp = os.open('/sys/kernel/debug/mt7921_sdr/play', os.O_WRONLY)
        print(f'{time.time():.3f} play start', flush=True)
        if not a.no_rt: os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(60))     # the write feeds the ring (4.9 ms at 5 MS/s)
        try:
            os.write(fdp, hdr.tobytes() + words.tobytes())
        finally:
            os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0)); os.close(fdp)
            played, us, end, late, late16, worst, *_ = map(int, open('/sys/kernel/debug/mt7921_sdr/dac').read().split())
            extra = f', {late16} samples 16+ cycles late, worst {worst / 256 / 128:.3f} us' if a.play_clock != 'timer' else ''
            print(f'{time.time():.3f} play {a.play} ({a.play_clock}): {played} of {n} samples in {us} us = '
                  f'{played / max(us, 1):.4f} MS/s, end {end} (1 count, 2 stop, 3 deadline, 4 underrun, 5 no counter), '
                  f'{late} late resyncs{extra}; wall {time.time() - t0:.3f} s', flush=True)
            if a.play_clock == 'dram': print('feeder: ' + open('/sys/kernel/debug/mt7921_sdr/dplay_stat').read().strip().replace('\n', '\nfeeder: '), flush=True)
    elif a.dac and not a.dry_run:
        stp, amp, i0, q0, per, cnt = a.dac.split()
        t0 = time.time()
        try:
            with open('/sys/kernel/debug/mt7921_sdr/dac', 'w') as f:
                f.write(f'{stp} {amp} {i0} {q0} {per} {cnt} {int(a.hold * 1e6)}')
        finally:
            played, us, end, *_ = map(int, open('/sys/kernel/debug/mt7921_sdr/dac').read().split())
            print(f'{time.time():.3f} dac: {played} samples in {us} us = {played / max(us, 1):.4f} MS/s, end {end} '
                  f'(1 count, 2 stop, 3 deadline); wall {time.time() - t0:.3f} s', flush=True)
    elif a.watch:
        import glob, json
        import numpy as np
        NB, FS = 8192, 20e6                                           # wsdr_rxtest --rate 2 at 5800 MHz
        wf, win = os.open(a.watch + '/bus8.u64', os.O_RDONLY), np.hanning(NB); near = np.abs(np.fft.fftfreq(NB, 1 / FS) - 5e6) < 1e5
        s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
        def newest():
            k = os.fstat(wf).st_size // (8 * NB) - 1; x = np.frombuffer(os.pread(wf, 8 * NB, k * 8 * NB), '<u8'); z = s12(x) + 1j * s12(x >> 12)
            return k, 10 * np.log10(np.sum(np.abs(np.fft.fft((z - z.mean()) * win)[near]) ** 2) + 1)
        def settle(on, tmax):                                         # the carrier is on (off) in 3 different blocks in a row
            t, last, n = time.time(), -1, 0
            while time.time() - t < tmax:
                k, l = newest()
                if k != last: last = k; n = n + 1 if (l > 100) == on else 0
                if n == 3: return True
                time.sleep(0.0005)
            return False
        def dump():                                                   # the PHY pages leak_bisect.py reads
            t, d = time.time(), {}
            for pg in (0x8308f, 0x83080, 0x8300d, 0x8300c, 0x830ad, 0x830ac, 0x83081, 0x8308a, 0x8308b):
                if time.time() - t > 2.2: break
                for ad in range(pg << 12, (pg << 12) + 0x1000, 4): d[f'{ad:08x}'] = rd(ad)
            print(f'{time.time():.4f} dumped {len(d)} registers in {time.time() - t:.2f} s', flush=True); return d
        def regs():
            for ad in reversed(addrs): wr(ad, 0xffffffff, before[ad])
        def rst(): wr(RST, 0xffffffff, 0x38048); wr(RST, 0xffffffff, before[RST])
        def start():
            for x in SEQ: wr(*x)
        def synth(): open(RF, 'w').write(f'1 c68 {0x80000000 | WORD:x}')
        def capture():
            f = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(f, CHAIN, struct.pack('<I', 0)); fcntl.ioctl(f, START, struct.pack('<II', 40, FREQ_MHZ)); time.sleep(0.05); fcntl.ioctl(f, STOP)
            while os.read(f, 4 << 20): pass
            os.close(f)
        def part(*ads):                                               # only these back to their values from before, then the start
            def f():
                for ad in ads: wr(ad, 0xffffffff, before[ad])
            return f
        D4 = (0x830ad4d0, 0x830ad4d8)
        def d4off():
            for ad in D4: wr(ad, 0xffffffff, before[ad])
        def d4on():
            for x in SEQ:
                if x[0] in D4: wr(*x)
        CURES = [('d4d0/d4d8 toggle alone', (d4off, d4on)), ('d4d0/d4d8 back + start', (d4off, start)), ('registers back + start', (regs, start))]
        stat = lambda: ' '.join(f'rf{x:03x}={rfrd(x):08x}' for x in (0x160, 0x18c, 0x1a4, 0x250, 0x254, 0x5f0))
        print(f'values {a.d4}', flush=True)
        end = t_on + a.hold; good = settle(True, 0.3); print(f'{time.time():.4f} status {"on " if good else "off"} {stat()}; carrier seen {(time.time() - t_on) * 1e3:.0f} ms after the start: {good}', flush=True)
        if good and a.hold > 5:
            d = dump()
            if settle(True, 0.05) and rfrd(0x1a4) & 1 << 5: json.dump(d, open(f"{a.watch}/on-{len(glob.glob(a.watch + '/on-*.json'))}.json", 'w'))
        while time.time() < end - 0.6:
            if good and not settle(False, min(0.2, end - 0.6 - time.time())): continue
            n = len(glob.glob(a.watch + '/event-*.json')); t_off = time.time(); print(f'{t_off:.4f} EVENT {n}: carrier off {t_off - t_on:.3f} s after the start, status {stat()}', flush=True)
            d = dump() if a.hold > 5 and end - t_off > 1.8 else {}; still = settle(False, 0.05); won = None; tried = []
            for name, acts in CURES:
                if not still or time.time() > end - 0.6: break
                for f in acts: f()
                tried.append(name)
                if settle(True, 0.07): won = name; break
            print(f'{time.time():.4f} EVENT {n}: ' + ('came back by itself' if not still else f'tried {tried}, back after: {won}'), flush=True)
            json.dump(dict(t=t_off, after_on=t_off - t_on, tried=tried, won=won, regs=d), open(f'{a.watch}/event-{n}.json', 'w')); good = won is not None or not still
            if not good: break
        if good and settle(True, 0.05):                               # what does the toggle do to a carrier that is on?
            print(f'{time.time():.4f} toggle', flush=True); d4off(); d4on(); time.sleep(0.1)
        os.close(wf)
    elif a.revive:
        STEPS = [('GO', [(0x8308fc00, 1 << 30, 0), (0x8308fc00, 0, 1 << 30)]), ('load', [(0x8308fc0c, 0, 1), (0x8308fc0c, 1, 0)]),
                 ('path', [(0x8308fc20, 1, 0), (0x8308fc20, 0, 1)]), ('d008', [(0x8300d008, 0xffff, before[0x8300d008] & 0xffff), (0x8300d008, 0xffff, 0x1dd0)]),
                 ('masks', [(x, 0xffffffff, v) for x in (0x83080004, 0x83080008) for v in (before[x], 0xffffff)]), ('whole start', SEQ)]
        was, k = {ad: rd(ad) for ad in addrs + [RST]}, 0
        while time.time() < t_on + a.hold - a.revive:
            time.sleep(a.revive)
            now = {ad: rd(ad) for ad in addrs + [RST]}                # before the step: what changed on its own
            t = time.time()
            for x in STEPS[k % len(STEPS)][1]: wr(*x)
            print(f'{t:.4f} step {STEPS[k % len(STEPS)][0]}' + ''.join(f' {ad:08x}:{was[ad]:08x}->{v:08x}' for ad, v in now.items() if v != was[ad]), flush=True)
            k += 1
        time.sleep(max(0, t_on + a.hold - time.time()))
    elif a.dc_seq:
        seq = [tuple(map(int, x.split(','))) for x in a.dc_seq.split(';')]
        if max(max(abs(i), abs(q)) for i, q in seq) > 2047:
            raise SystemExit('dc-seq words must be 12-bit signed')
        k = 0
        while time.time() < t_on + a.hold:
            i, q = seq[k % len(seq)]
            wr(0x8308fc08, 0xffffffff, (i & 0xfff) | (q & 0xfff) << 16)
            print(f'{time.time():.3f} dc {i},{q}', flush=True)
            k += 1
            time.sleep(min(a.dc_step, max(0.0, t_on + a.hold - time.time())))
    elif a.poll > 0:
        log = []
        while time.time() < t_on + a.hold:
            if a.reload and not a.dry_run:
                with open(RF, 'w') as f:
                    f.write(f'1 c68 {0x80000000 | WORD:x}')
            log.append((time.time() - t_on, rfrd(0xdac), rfrd(0xd7c), rfrd(0xc68)))
            time.sleep(a.poll)
        for t, dac, d7c, c68 in log:
            print(f'  {t:5.2f} s: dac {dac:08x} d7c {d7c:08x} c68 {c68:08x}', flush=True)
    else:
        time.sleep(a.hold)
finally:
    restore()
