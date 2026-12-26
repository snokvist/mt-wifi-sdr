# The vendor firmware's TX_GAIN_CODE (RF test function 30) with its own tone: does the level follow, and which registers?  sudo python3 -I gain2.py OUTDIR   stock mode with the test build gainfind, wlp2s0 monitor at 5825 MHz.
# TRANSMITS a tone at 5825 MHz, power 0; each burst at most 8 s. Codes upwards; stops when the level is 3 dB above the one without a code.
import glob, json, os, signal, subprocess, sys, time
src = open(os.path.dirname(os.path.abspath(__file__)) + '/again2.py').read()
a, b = src.index("if (open('/sys/module"), src.index('def phy('); src = src[:a] + "say = lambda *a: print(*a, flush=True); db = lambda x: 10 * np.log10(max(x, 1e-15)); os.makedirs(OUT, exist_ok=True)\n" + src[b:src.index('def send(idx)')]; exec(compile(src, 'again2', 'exec'))
DBG = glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76')[0]; TC = DBG + '/test_ctrl'; CODES = [int(x) for x in os.environ.get('CODES', '4 12 20 28 36 44').split()]
i = subprocess.run(['iw', 'dev', 'wlp2s0', 'info'], capture_output=True, text=True).stdout
if 'type monitor' not in i or '(5825 MHz)' not in i: sys.exit('not in monitor mode at 5825 MHz')
def tc(*x):
    with open(TC, 'w') as f: f.write('%d %d %d' % x)
def query(n): tc(2, n, 0); return open(TC).read().split()
def rr(ad, n):
    with open(DBG + '/mcu_rr', 'w') as f: f.write(f'{ad:x} {n}')
    return dict(l.split() for l in open(DBG + '/mcu_rr'))
SETS = [[(0x99000200, 32), (0x99010200, 32), (0x8300c000, 4), (0x8300c200, 32), (0x8300c500, 8), (0x83007240, 8)], [(0x99000000, 448)], [(0x8300c000, 384)], [(0x83007000, 256), (0x99000b00, 128)]]
on = False
def stop():
    global on
    signal.alarm(0)
    for x in ((1, 1, 0), (0, 0, 0)):
        try: tc(*x)
        except OSError as e: say('stop step', x, e)
    on = False
for s in (signal.SIGTERM, signal.SIGINT, signal.SIGALRM): signal.signal(s, lambda *_: sys.exit('stopped'))
def start(code):
    """test mode, channel, power 0, the code, tone on"""
    signal.alarm(9); tc(0, 1, 0); time.sleep(.3); tc(1, 18, 5825000); time.sleep(.2); tc(1, 2, 0); tc(1, 5, 0)
    if code is not None: tc(1, 30, code)
    tc(1, 1, 15); time.sleep(.8)
res = []; rc = 1; rx = None
def level(a, b): f, P, top = rx.psd(a, b); m = abs(f - 5825) < .5; return [round(db(P[c][m].sum()), 1) for c in (0, 1)], round(float(top), 2)
try:
    for n in ('runtime-pm', 'deep-sleep'): open(f'{DBG}/{n}', 'w').write('0')
    rx = Rx(5820, 0); time.sleep(.3); q = time.time(); say('off:', level(q - .2, q - .02)); ref = None
    for code in [None] + CODES + [None]:
        try: start(code); q = time.time(); lv = level(q - .2, q - .02); time.sleep(.2); regs = {}; [regs.update(rr(*x)) for x in SETS[0]]
        finally: stop()
        time.sleep(.3); q = time.time(); res.append(dict(code=code, level=lv[0], top=lv[1], regs=regs, after=level(q - .15, q - .02)[0])); say('code', code, 'level', *lv, 'after', res[-1]['after'], 'gain code query', '')
        m = db(sum(10 ** (v / 10) for v in lv[0]))
        if ref is None:
            ref = m
            if m < -50: raise RuntimeError('no tone')
        elif m > ref + 3: say('3 dB above normal: no higher code'); break
    rc = 0
except (RuntimeError, OSError) as e: say('STOPPED', repr(e))
finally:
    stop()
    if rx: rx.stop()
    json.dump(res, open(OUT + '/gain2.json', 'w'))
A = res[0]['regs'] if res else {}
for o in res[1:]: say('code', o['code'], {k: f'{A[k]}>{v}' for k, v in o['regs'].items() if v != A[k]})
sys.exit(rc)
