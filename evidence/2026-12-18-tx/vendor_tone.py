# mt-wifi-sdr evidence (FINDINGS "TX"). One burst of the vendor firmware's own single tone (RF test command 15),
# stock mode: the readback build (driver/mt76-adie-read.patch + driver/mt76-test-ctrl.patch) loaded with sdr=0,
# wlp2s0 in monitor mode at 5805 MHz. Owner OK 2026-12-18: 5805 MHz only, chain 0, lowest power, <= 8 s.
# IDs from MediaTek's rftest.h: RF_AT_FUNCID_COMMAND 1 (STOPTEST 0, SINGLE_TONE 15), POWER 2, ANTENNA 5,
# CHNL_FREQ 18, TEMP_SENSOR 43. Every exit path stops the tone and leaves test mode (SIGINT/SIGTERM/SIGALRM too).
# usage: sudo python3 -I vendor_tone.py [--hold S] [--power P] [--poll S] [--dump DIR] [--dump-at S] [--no-tone]
#   --poll: query the temperature sensor every POLL s; --dump: PHY ranges (and A-die with --adie) once at
#   --dump-at s into the hold, to DIR/phy.{on,off} (--adie adds the A-die blocks); --no-tone: the same in test mode without the tone.
import argparse, glob, os, re, signal, subprocess, sys, time
ap = argparse.ArgumentParser()
ap.add_argument('--hold', type=float, default=4.0)
ap.add_argument('--power', type=int, default=0)
ap.add_argument('--poll', type=float, default=0)
ap.add_argument('--dump', default='')
ap.add_argument('--dump-at', type=float, default=1.0)
ap.add_argument('--adie', action='store_true')
ap.add_argument('--no-tone', action='store_true')
ap.add_argument('--freq-khz', type=int, default=0, help='RF_AT_FUNCID_CHNL_FREQ (18) before the tone: 5805000 only')
ap.add_argument('--tx-path', type=int, default=-1, help='RF_AT_FUNCID_SET_TX_PATH (113) value before the tone')
a = ap.parse_args()
if not 0 < a.hold <= 8:
    sys.exit('hold must be in (0, 8] s')
DBG = glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76')[0]
TC = os.path.join(DBG, 'test_ctrl')
PHY_RANGES = [(0x8308fc00, 16), (0x8309fc00, 16), (0x8300c000, 4), (0x8301c000, 4), (0x8300c500, 4), (0x8301c500, 4),
              (0x8300d000, 4), (0x8301d000, 4), (0x83080000, 8), (0x83090000, 8), (0x83081000, 4), (0x83091000, 4),
              (0x830ad4c0, 8), (0x830ac000, 32), (0x8308a000, 8), (0x8308b000, 16)]
# A-die through the same REG_READ (0x99BB0RRR; bank 0 here is our bridge's port 1, the synthesizer's)
ADIE_RANGES = [(0x99000500, 128), (0x99010500, 128), (0x99000b00, 192), (0x99010b00, 192)]
info = subprocess.run(['iw', 'dev', 'wlp2s0', 'info'], capture_output=True, text=True).stdout
m = re.search(r'channel \d+ \((\d+) MHz\)', info)
if 'type monitor' not in info or not m or m.group(1) != '5805':
    sys.exit(f'wlp2s0 must be in monitor mode at 5805 MHz: {info!r}')


def tc(act, p0, p1):
    with open(TC, 'w') as f:
        f.write(f'{act} {p0} {p1}')


def q(func):
    tc(2, func, 0)
    r = open(TC).read().split()
    return int(r[0]), int(r[1], 16), int(r[2], 16)


def dump(tag):
    if not a.dump:
        return
    os.makedirs(a.dump, exist_ok=True)
    t0 = time.time()
    with open(os.path.join(a.dump, f'phy.{tag}'), 'w') as out:
        for addr, n in PHY_RANGES + (ADIE_RANGES if a.adie else []):
            with open(os.path.join(DBG, 'mcu_rr'), 'w') as f:
                f.write(f'{addr:x} {n}')
            out.write(open(os.path.join(DBG, 'mcu_rr')).read())
    print(f'  dump {tag}: {time.time() - t0:.2f} s', flush=True)


done = False


def stop(*_):
    global done
    if done:
        return
    done = True
    signal.alarm(0)
    for act, p0, p1 in ((1, 1, 0), (0, 0, 0)):          # STOPTEST, then normal mode
        try:
            tc(act, p0, p1)
        except OSError as e:
            print(f'stop step {act} {p0} {p1} failed: {e}', flush=True)
    print(f'{time.time():.3f} restored: tone stopped, test mode left', flush=True)


def on_signal(signum, _):
    stop()
    sys.exit(f'signal {signum}: stopped')


for fn in ('runtime-pm', 'deep-sleep'):
    open(os.path.join(DBG, fn), 'w').write('0')
signal.signal(signal.SIGINT, on_signal)
signal.signal(signal.SIGTERM, on_signal)
signal.signal(signal.SIGALRM, on_signal)
signal.alarm(int(a.hold) + 8)                                     # backstop
try:
    tc(0, 1, 0)                                                   # test mode
    time.sleep(0.3)
    print('queries: ' + ' '.join(f'{n}={q(f)}' for n, f in (('chnl_freq', 18), ('power', 2), ('antenna', 5),
                                                              ('temp', 43))), flush=True)
    if a.freq_khz:
        if a.freq_khz != 5805000:
            raise SystemExit('only 5805000 kHz')
        tc(1, 18, a.freq_khz)
        time.sleep(0.2)
        print(f'chnl_freq after set: {q(18)}', flush=True)
    tc(1, 2, a.power)
    tc(1, 5, 0)
    if a.tx_path >= 0:
        tc(1, 113, a.tx_path)
    if a.dump:
        dump('off')
    if not a.no_tone:
        tc(1, 1, 15)
    t_on = time.time()
    print(f'{t_on:.3f} tone on: vendor single tone, power {a.power}, antenna 0, tx path {a.tx_path} at 5805 MHz' +
          (' (NO TONE)' if a.no_tone else ''), flush=True)
    dumped = not a.dump
    log = []
    while time.time() < t_on + a.hold:
        if not dumped and time.time() >= t_on + a.dump_at:
            dump('on'); dumped = True
        if a.poll:
            log.append((time.time() - t_on, q(43)))
            time.sleep(a.poll)
        else:
            time.sleep(0.05)
finally:
    stop()
for t, r in log:
    print(f'  {t:5.2f} s: temp {r}', flush=True)
