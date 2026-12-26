# many.py, run inside far7.py: STEP = STRENGTH:many:GROUPS:STARTS:SECONDS:LO_KHZ[:MODES]. MODES, taking turns by group: n as always, h the bus clock held through the group (debugfs tx_hold), x n and p in turn within the group, p a period of 24 1/256 cycles instead of 24: the store's phase moves on by a cycle every 256 samples. Quick new starts one after the other as the link does them, the same packets each time; the 8812BU beside the card records each group.
w_ = STEPS[0].split(':'); power, NG, NS, secs, lo = int(w_[0]), int(w_[2]), int(w_[3]), float(w_[4]), float(w_[5]); UP, DN = 16, 15; RATE = int(FS * UP / DN); MODES = w_[6] if len(w_) > 6 else 'n'; DIVS = [int(x) for x in w_[7].split(',')] if len(w_) > 7 else [1]; DIV = 1          # DIVS: slowed down, 24 DIV cycles a sample, the same samples; one DIV for each round of MODES
HOLD = '/sys/kernel/debug/mt7921_sdr/tx_hold'; RFD = '/sys/kernel/debug/mt7921_sdr/rf'
def rfr(p, r):
    with open(RFD, 'w') as f: f.write(f'{p:x} {r:x}')
    return int(open(RFD).read().split()[1], 16)
WORDS = [(p, r) for p in (0, 1) for r in list(range(0, 0x700, 4)) + list(range(0xb00, 0x1000, 4))]
X = [shape(mix7.make(0, k, float(KHZ) - lo)) for k in range(int(secs * 100))]
def paced():
    t = time.monotonic()
    for k, x in enumerate(X[:int(secs * 100 / DIV)]):
        if (w := t + k * DIV / 100 - time.monotonic()) > 0: time.sleep(w)
        yield x
try:
    if not DRY and os.path.exists(HOLD.replace('tx_hold', 'tx_phase')):          # test build: the load times with the transmitter off first, 3 streams
        try:
            open(G, 'w').write('Y')
            if open(G).read().strip() != 'Y': raise RuntimeError('tx_dry')
            for _ in range(3):
                q = T.stream(iter(X[:5]), RATE, power, mhz=5745 + lo / 1e3)
                if q['end'] != 1: raise RuntimeError(f'dry: {q}')
        finally: open(G, 'w').write('N')
        if open(G).read().strip() != 'N': raise RuntimeError('tx_dry')
    for g in range(NG):
        d = tempfile.mkdtemp(prefix='many-', dir='/dev/shm'); rx = subprocess.Popen([RXT, '--pid', '0xb812', '--bus', BUS, '--port', '1', '--freq', str(int(5745e6 - N.OFF)), '--rate', '2', '--gain', '0', '--seconds', str(NS * (secs + .2) + 3), '--rec', d + '/r', '--rec-format', 'u64'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def rec(t):
            e = time.time() + 9
            while time.time() < e and rx.poll() is None:
                try:
                    r = N.Recording(d + '/r')
                    if r.n and r.t[-1] > t: return r
                except (OSError, ValueError): pass
                time.sleep(.05)
            raise RuntimeError('the receiver does not run')
        rec(time.time()); t = time.time(); r = rec(t + .55); i, j = np.searchsorted(r.t, [t, t + .5]); l0 = N.line(r, i, j)
        if why := N.busy(r, i, j): raise RuntimeError(f'the channel is not free: {why}')
        S_ = []; mode = MODES[g % len(MODES)]; DIV = DIVS[g // len(MODES) % len(DIVS)]; RATE = int(FS * UP / DN / DIV); HM = 'habcdefgi'          # bus held: h as it comes, a to g and i with phase 0 to 7
        PH = HOLD.replace('tx_hold', 'tx_phase')          # 0 to 7: that phase (debugfs tx_phase), r: at random
        if os.path.exists(PH): open(PH, 'w').write(mode if mode.isdigit() else '8')
        elif mode in '01234567r': raise RuntimeError('no tx_phase')
        SW = HOLD.replace('tx_hold', 'tx_sw'); sw, ph = (divmod(ord(mode) - 65, 8) if 'A' <= mode <= 'X' else (-1, 0))          # A-H, I-P, Q-X: phase 0 to 7 with switch-on level 1, 2, 3 (debugfs tx_sw)
        if os.path.exists(SW): open(SW, 'w').write(str(sw + 1))
        elif sw >= 0: raise RuntimeError('no tx_sw')
        if sw >= 0: open(PH, 'w').write(str(ph))
        if mode in 'abcdefgi': open(PH, 'w').write(str('abcdefgi'.index(mode)))
        SL = HOLD.replace('tx_hold', 'tx_slip')          # u to z: the stores move by 1, 2, 4, 6, 8, 5 cycles once every 40 blocks (debugfs tx_slip)
        if os.path.exists(SL): open(SL, 'w').write(str(dict(zip('uvwXyz'.lower(), (1, 2, 4, 6, 8, 5))).get(mode, 0) if mode != 'x' else 0))
        elif mode in 'uvwyz': raise RuntimeError('no tx_slip')
        AR = HOLD.replace('tx_hold', 'tx_arm'); ar = 'jklmoqst'.find(mode)          # the arm word at cycle 0 to 7, the first sample at 0 (debugfs tx_arm)
        if os.path.exists(AR): open(AR, 'w').write(str(ar + 1) if os.path.exists(PH) else str(ar if ar >= 0 else 1))          # PR build: the cycle itself, 1 its default; test build: 1 to 8, 0 untimed
        elif ar >= 0: raise RuntimeError('no tx_arm')
        if ar >= 0 and os.path.exists(PH): open(PH, 'w').write('0')
        if os.path.exists(HOLD): open(HOLD, 'w').write('NY'[mode in HM])
        elif mode in HM: raise RuntimeError('no tx_hold')
        for s in range(NS):
            if s == NS - 1 and mode in HM: open(HOLD, 'w').write('N')          # the last one puts the clock back
            before = [rfr(*x) for x in WORDS] if len(DIVS) == 1 else []; t0 = time.time(); q = T.stream(paced(), 5332465 if (mode == 'p' or mode == 'x' and s % 2) else RATE, power, mhz=5745 + lo / 1e3); S_.append((t0, time.time(), q, before))
            if q['end'] != 1 or q['errno'] or q['cuts'] or q['late']: raise RuntimeError(f'not sent as it should be: {q}')
        t1 = time.time(); r = rec(t1 + .65); i, j = np.searchsorted(r.t, [t1 + .1, t1 + .6]); l1 = N.line(r, i, j); why = N.busy(r, i, j)
        for s, (a, b, q, before) in enumerate(S_):
            i = int(np.searchsorted(r.t, a + .06)); np.save(f'{OUT}/m-{g}-{s}.npy', r.z(i, min(i + int(.12 * N.FS / N.NB), r.n - 1)).ravel()); res.append(dict(div=DIV, mode=('p' if s % 2 else 'n') if mode == 'x' else mode, g=g, s=s, t0=a, t1=b, res=q, rf=before))
        end_rx(); say(f'group {g}: {NS} starts, line before {l0:.0f}, after {l1:.0f}')
        if why or l1 > l0 + 6: raise RuntimeError(f'is the transmitter off? {why}')
    say('all steps done'); rc = 0
except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e: say('many.py:', repr(e)); rc = 1
finally:
    if os.path.exists(HOLD): open(HOLD, 'w').write('N')
    end_rx(); json.dump(res, open(OUT + '/many.json', 'w')); json.dump([], open(OUT + '/far7.json', 'w'))
