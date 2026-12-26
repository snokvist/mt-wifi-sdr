# The sender's frequency, corrected by what the other end hears.   python3 -I follow.py: the simulation (no radio)
# Receiver: Listener collects the offset its chip reports with every packet (cfo_tail; UNIT kHz at 5 MHz width, good to +-78) and makes a report every EVERY s: mean, number.
# Sender: Follower turns reports into a shift, in kHz, for whole packets. Half of the offset a report, at most STEP. No report for HOLD s although packets went out: it
# searches around the last good value, first near, then further, until something comes back. HOLD is long, as lost reports alone mean nothing: the card moves by less than 1 kHz a second.
# LO: a shift of RETUNE kHz or more belongs into the card's tuning, or its leftover carrier sits beside the signal's centre. retune() moves it there (LO + SHIFT stays the
# same, so the other end notices only a gap); the sender then starts its stream again. The first report of FIRST packets or more counts in full, and into the LO at once: half a
# second with 50 kHz in the samples cost the MT7921 16 packets (link13a, link14a). So only the link's own packets may go into the Listener (SA), and few of them give the median.
# EVM: now and then the MT7921's transmitter starts in a poor state (evm -30 instead of -39 dB, 2026-12-26 link10b) and stays in it until it is started again. Reports carry the
# median evm; after three above POOR dB renew() says so, at first after WAIT s, each time it didn't help after twice as long (noise or distance can't be cured that way).
import json
UNIT, EVERY, STEP, HOLD, DWELL, HOME, LIMIT, RETUNE, LO_MAX = 78.125 / 128, .5, 5., 10., 1.2, 5., 120., 8., 100.; POOR, WAIT, WAIT_MAX = -33, 2., 60.; FIRST = 5; SA = '57427505d600'          # the sender address of wifi_np.py, as the receiver's log shows it
class Listener:
    def __init__(s): s.v = []; s.q = []; s.seq = 0; s.next = None
    def packet(s, cfo, evm=None): s.v.append(cfo); evm is None or s.q.append(evm)
    def report(s, now):
        """bytes to send back, or None; call it often"""
        if s.next is None: s.next = now + EVERY
        if now < s.next: return None
        s.next = now + EVERY; v, s.v = s.v, []; q, s.q = sorted(s.q), []
        if not v: return None
        s.seq += 1; v.sort(); k = len(v) // 5 if len(v) >= 10 else (len(v) - 1) // 2; w = v[k:len(v) - k]; return json.dumps(dict(seq=s.seq, khz=round(sum(w) / len(w) * UNIT, 2), n=len(v), **(dict(evm=round(q[len(q) // 2])) if q else {}))).encode()
class Follower:
    SEARCH = (40, -40, 80, -80, 20, -20, 60, -60)          # HOME s at the good value before each: perhaps only the reports are lost, and the link itself is fine
    def __init__(s, shift=0., lo=0.): s.shift = s.good = shift; s.lo = lo; s.cold = None; s.first = True; s.calm = False; s.seq = 0; s.heard = None; s.sent = None; s.at = None; s.k = 0; s.poor = 0; s.wait = WAIT; s.new = None
    def packet(s, now): s.sent = now; s.heard = now if s.heard is None else s.heard          # (the clock starts with the first packet)
    def report(s, data, now):
        try: r = json.loads(data); seq, khz, n = int(r['seq']), float(r['khz']), int(r['n']); evm = float(r.get('evm', POOR))
        except (ValueError, KeyError, TypeError): return
        if not (abs(khz) <= 79 and n > 0) or 0 <= s.seq - seq < 1000 and now - (s.heard or 0) < 3: return          # nonsense, or an old one that comes late; after 3 s without any the other end has started again
        s.seq = seq; s.heard = now
        if n >= 3 and 'evm' in r: s.poor = s.poor + 1 if evm > POOR else 0; s.wait = s.wait if s.poor else WAIT
        if s.at is not None: s.at = None; s.good = s.shift; return                           # found again: this report may still be from the place before
        f = s.first and n >= FIRST; ok = not s.first and n >= FIRST and abs(khz) <= 3; d = khz if f else max(-STEP, min(STEP, khz / 2)); s.calm = abs(khz) <= 5 or f; s.first = s.first and not f; s.shift = s.good = max(-LIMIT, min(LIMIT, s.shift - d))
        if s.cold is None and ok: s.cold = s.lo + s.shift          # what the card needed at its start, once a second report agrees: worth remembering for the next one
    def retune(s):
        """True: tune the card to LO kHz beside its channel now, SHIFT is already without it"""
        lo = max(-LO_MAX, min(LO_MAX, round(s.lo + s.shift, 1)))
        if not s.calm or s.at is not None or abs(lo - s.lo) < RETUNE: return False
        s.shift = s.good = s.shift - (lo - s.lo); s.lo = lo; s.calm = False; s.poor = 0; return True
    def renew(s, now):
        """True: start the transmitter again now, the other end hears it poorly"""
        if s.poor < 3 or s.at is not None or s.new is not None and now - s.new < s.wait: return False
        if s.new is not None: s.wait = min(WAIT_MAX, 2 * s.wait)
        s.new = now; s.poor = 0; return True
    def tick(s, now):
        """often; moves the shift while searching"""
        if s.heard is None or s.sent is None or now - s.heard < HOLD or now - s.sent > 1: return
        if s.at is None: s.at = now; s.k = 0
        elif now - s.at >= HOME + DWELL: s.at = now; s.k = (s.k + 1) % len(s.SEARCH)
        s.shift = s.good if now - s.at < HOME else max(-LIMIT, min(LIMIT, s.good + s.SEARCH[s.k]))
if __name__ == '__main__':
    import random, sys; bad = 0
    def run(name, drift, secs, lose=lambda t: 0., delay=.05, start=0., rate=100, want=(3., 0.), settle=10):
        """drift(t) kHz; want: largest offset after SETTLE s, share of packets lost"""
        global bad; rnd = random.Random(1); L, F = Listener(), Follower(start); Q = []; off = []; lost = n = tunes = 0; t = 0.
        while t < secs:
            t += 1 / rate; F.packet(t); F.tick(t); tunes += F.retune(); e = drift(t) + F.shift + F.lo; n += 1
            if abs(e) < 78: L.packet(max(-128, min(127, round(e / UNIT + rnd.gauss(0, .5)))))
            else: lost += 1
            r = L.report(t)
            if r and rnd.random() >= lose(t): Q.append((t + delay, r))
            while Q and Q[0][0] <= t: F.report(Q.pop(0)[1], t)
            if t > settle: off.append(abs(e))
        ok = max(off) <= want[0] and lost / n <= want[1]; bad += not ok; print(f'{"ok  " if ok else "FAIL"} {name}: at most {max(off):.1f} kHz off after {settle} s, {100 * lost / n:.1f} % lost, tuned {tunes} times, LO {F.lo:+.0f} kHz')
    warm = lambda t: 20 + (-2.8 * t / 5 if t < 5 else -2.8 + .0218 * (t - 5) ** 2 if t < 40 else 23.9 + 1.5 * (t - 40))          # as measured, then on at 1.5 kHz/s
    run('no correction, for comparison (it has to fail)', lambda t: warm(t) , 90, lose=lambda t: 1., want=(1e9, 1)); base = bad
    run('drift as measured, going on', warm, 90); run('the same, half of the reports lost', warm, 90, lose=lambda t: .5, want=(20, 0)); run('the same, reports 0.6 s late', warm, 90, delay=.6, want=(4, 0))
    run('starts 60 kHz off', lambda t: 40, 30, start=20.); run('no reports from 40 to 48 s', warm, 90, lose=lambda t: 40 < t < 48, want=(14, 0)); run('no reports from 40 to 70 s, the link itself fine: the search costs packets', warm, 90, lose=lambda t: 40 < t < 70, want=(150, .25)); run('few packets, 4 a second', warm, 90, rate=4)
    run('jumps by 100 kHz at 30 s: lost, then found', lambda t: 100 * (t > 30), 90, want=(150, .3)); run('starts 110 kHz off', lambda t: 110, 60, want=(3, .5), settle=40)
    F = Follower(); F.packet(0); [F.report(x, 1) for x in (b'', b'x', b'{}', b'{"seq":1,"khz":1e9,"n":3}', b'{"seq":1,"khz":NaN,"n":3}', b'[1]')]; ok = F.shift == 0; F.report(b'{"seq":5,"khz":4,"n":5}', 1); F.report(b'{"seq":4,"khz":70,"n":5}', 1); ok &= F.shift == -4; F.report(b'{"seq":1,"khz":0,"n":3}', 9); ok &= F.seq == 1; bad += not ok; print('ok  ' if ok else 'FAIL', 'nonsense and old reports change nothing, the other end may start again')
    L = Listener(); L.report(0); [L.packet(x) for x in (80, 80, 80, -120, 81)]; ok = abs(json.loads(L.report(1))['khz'] - 80 * UNIT) < .1; F = Follower(); F.packet(0); F.report(b'{"seq":1,"khz":60,"n":4}', 1); ok &= F.shift == -5 and F.first
    F.report(b'{"seq":2,"khz":50,"n":5}', 1.5); ok &= F.shift == -55 and F.cold is None and F.retune() and F.lo == -55; F.report(b'{"seq":3,"khz":2,"n":50}', 2); ok &= F.cold == -56; F.report(b'{"seq":4,"khz":2,"n":50}', 2.5); ok &= F.cold == -56
    F = Follower(); F.packet(0); F.report(b'{"seq":1,"khz":50,"n":5}', 1); F.retune(); F.report(b'{"seq":2,"khz":-40,"n":50}', 2); ok &= F.cold is None; bad += not ok; print('ok  ' if ok else 'FAIL', 'one wrong packet of five, too few for a first report, a value to remember only when a second report agrees')
    def starts(name, evm, secs, want):
        """evm(start number, t); want: smallest and largest number of new starts, latest one"""
        global bad; L, F = Listener(), Follower(); at = []; t = 0.
        while t < secs:
            t += .01; F.packet(t); L.packet(0, evm(len(at), t)); r = L.report(t); r and F.report(r, t)
            if F.renew(t): at.append(round(t, 1))
        ok = want[0] <= len(at) <= want[1] and (not at or at[-1] <= want[2]); bad += not ok; print('ok  ' if ok else 'FAIL', f'{name}: new starts at {at} s')
    starts('good all the time', lambda k, t: -39, 300, (0, 0, 0)); starts('poor until the third new start', lambda k, t: -30 if k < 3 else -39, 300, (3, 3, 12)); starts('always poor (noise): seldom', lambda k, t: -25, 600, (8, 16, 600)); starts('poor again at 100 s', lambda k, t: -30 if k < 1 or 100 < t and k < 2 else -39, 200, (2, 2, 103))
    sys.exit(bool(bad))
