# MT7921, TRANSMITTER OFF: its bus clock 0x81026004 [7:2] = D from 10 (80 MHz, if it is 960 / (D + 2)) to 8, 6, 4 and back. Stops at the first error.   sudo python3 bus.py TOOLS [SECONDS_AT_TOP]
import os, random, subprocess, sys, time
sys.path.insert(0, sys.argv[1]); import sdr_tx as T, numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; R = 0x81026004; LONG = float(sys.argv[2]) if len(sys.argv) > 2 else 8
def say(*a): print(time.strftime('%T'), *a, flush=True); os.fsync(1)
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
open(D + 'tx_dry', 'w').write('Y'); X = np.random.default_rng(1).integers(-24000, 24000, 1 << 18, dtype=np.int16).tobytes(); t00 = time.time()
fd = os.open(D + 'phy', os.O_RDWR)
def op(a, c=0, s=0): os.lseek(fd, 0, 0); os.write(fd, b'%x %x %x' % (a, c, s)); v = os.pread(fd, 80, 0).split(); assert int(v[0], 16) == a; return int(v[1], 16)
def kern(): return [l for l in subprocess.run(['journalctl', '-k', '--since', f'@{t00:.3f}', '-o', 'cat'], capture_output=True, text=True).stdout.splitlines() if any(w in l.lower() for w in ('not idle', 'did not play', 'error', 'timeout', 'aer', 'not done', 'failed', 'went off'))]
def stream(rate, secs): n = int(rate * secs) * 4; return T.stream((X[:min(len(X), n - k)] for k in range(0, n, len(X))), rate)
def store(top=7.53e6): r = stream(top, 1); return r['samples'] / (r['samples'] / top + .0328) / 1e6 if r['end'] == 3 else float('nan')
def checks(n):
    """a value in and out: the tone's DC word (tone off) over the PHY bus, a word of the ring in data RAM; and two registers that must not change"""
    fix = [(a, op(a)) for a in (0x83081000, 0x8300d030)]; bad = 0
    for _ in range(n):
        for a, m in ((0x8308fc08, 0x0fff0fff), (0x02044000, 0xffffffff)): v = random.getrandbits(32) & m; bad += op(a, 0xffffffff, v) != v
        bad += sum(op(a) != v for a, v in fix)
    op(0x8308fc08, 0xffffffff, 0); return bad
def at(d, rates, secs):
    v = op(R, 0xfc, d << 2) if (op(R) >> 2 & 63) != d else op(R)
    if v >> 2 & 63 != d or v & ~0xfc != V0 & ~0xfc: raise RuntimeError(f'register {v:08x} after setting {d}')
    b = checks(150); s = [store() for _ in range(3)]; say(f'D = {d:2d} ({960 / (d + 2):.0f} MHz?): register {v:08x}, wrong values {b} of 600, stores ' + ' '.join(f'{x:.3f}' for x in s) + f' M/s = {1e3 / np.median(s):.1f} ns')
    if b or kern(): raise RuntimeError(f'errors: {b}, {kern()[:3]}')
    for q in rates:
        r = stream(q * 1e6, secs); ok = r['end'] == 1 and not (r['late'] or r['gaps'] or r['cuts'] or r['errno']); say(f'      {q} MS/s for {secs:.0f} s: {"on time" if ok else r}, ring low {r["ring_low"]}')
        if kern(): raise RuntimeError(kern()[:3])
V0 = op(R); say(f'as found {V0:08x}'); rc = 1
try:
    if V0 >> 2 & 63 != 10: raise RuntimeError('unexpected')
    at(10, (3.95,), 1.5); at(8, (4.2, 4.5), 1.5); at(6, (4.7, 5.0, 5.2), 2); at(4, (5.0, 5.5, 5.85, 6.0), 2); r = stream(5e6, LONG); say(f'      5 MS/s for {LONG:.0f} s:', r, 'wrong values', checks(150)); rc = 0
except (RuntimeError, OSError, AssertionError) as e: say('STOPPED:', repr(e))
finally:
    try: v = op(R, 0xfc, 40); say(f'put back: {v:08x}', 'same as found' if v == V0 else 'NOT AS FOUND')
    except (OSError, AssertionError) as e: say('PUTTING BACK FAILED', repr(e), '(the driver tries again when it goes)')
if not rc: at(10, (3.95,), 1.5)
open(D + 'tx_dry', 'w').write('N'); say('kernel log:', kern() or 'no complaints'); sys.exit(rc)
