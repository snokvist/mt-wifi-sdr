# Which words of the A-die and the PHY follow the transmit power of ordinary Wi-Fi packets? Reads only.   sudo python3 -I gain4.py OUTDIR
# Stock mode with the test build gainfind (debugfs mcu_rr reads through the vendor firmware), wlp2s0 monitor at 5825 MHz. TRANSMITS broadcast data frames, 6 Mb/s, 1500 bytes, nearly without a pause,
# with nl80211's SAR limit at LO and HI dBm in turn (it only lowers; the country's limit is 13), about 4 s each, at most 60 s.
import glob, json, os, signal, socket, struct, subprocess, sys, threading, time
src = open(os.path.dirname(os.path.abspath(__file__)) + '/again2.py').read()
a, b = src.index("if (open('/sys/module"), src.index('def phy('); src = src[:a] + "say = lambda *a: print(*a, flush=True); db = lambda x: 10 * np.log10(max(x, 1e-15)); os.makedirs(OUT, exist_ok=True)\n" + src[b:src.index('def send(idx)')]; exec(compile(src, 'again2', 'exec'))
DBG = glob.glob('/sys/kernel/debug/ieee80211/phy*/mt76')[0]; LEVELS = [int(x) for x in os.environ.get('CODES', '1 4 7 10 13').split()]; ROUNDS = 2; now = [0]; PHY = open('/sys/class/net/wlp2s0/phy80211/name').read().strip()
i = subprocess.run(['iw', 'dev', 'wlp2s0', 'info'], capture_output=True, text=True).stdout
if 'type monitor' not in i or '(5825 MHz)' not in i: sys.exit('not in monitor mode at 5825 MHz')
def rr(ad, n):
    with open(DBG + '/mcu_rr', 'w') as f: f.write(f'{ad:x} {n}')
    return dict(l.split() for l in open(DBG + '/mcu_rr'))
SETS = [(0x99000000, 448), (0x99000b00, 320), (0x99010000, 448), (0x99010b00, 320), (0x8300c000, 512), (0x8301c000, 512), (0x83007000, 256), (0x83017000, 256), (0x8300d000, 64), (0x8301d000, 64)]
go = threading.Event(); quit_ = threading.Event(); n = [0, 0]
def sender():
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW); s.bind(('wlp2s0', 0)); s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 60000)
    rt = struct.pack('<BBHI', 0, 0, 12, 1 << 2 | 1 << 15) + struct.pack('<BxH', 12, 8)          # rate 6 Mb/s; tx flags: no ACK expected
    f = rt + b'\x08\x00\x00\x00' + b'\xff' * 6 + b'\x02\x00\x00\x00\x00\x01' * 2 + b'\x00\x00'
    while not quit_.is_set():
        if not go.is_set(): time.sleep(.005); continue
        try: s.send(f + b'GAIN' + bytes([now[0] & 255]) + bytes(1471)); n[0] += 1
        except OSError: n[1] += 1; time.sleep(.001)
signal.signal(signal.SIGALRM, lambda *_: sys.exit('time is up')); signal.signal(signal.SIGTERM, lambda *_: sys.exit('stopped')); signal.alarm(75)
def level(a, b): f, P, top = rx.psd(a, b); m = abs(f - 5825) < 9; return [round(db(P[c][m].sum()), 1) for c in (0, 1)], round(float(top), 2)
res = []; rc = 1; rx = None; th = threading.Thread(target=sender, daemon=True)
try:
    for k in ('runtime-pm', 'deep-sleep'): open(f'{DBG}/{k}', 'w').write('0')
    rx = Rx(5820, 0); time.sleep(.3); q = time.time(); say('silent:', level(q - .2, q - .02)); th.start()
    for r in range(len(LEVELS) * ROUNDS):
        p = now[0] = LEVELS[r % len(LEVELS)]; subprocess.run(['iw', 'phy', PHY, 'set', 'sar_specs', '0', *[f'{k}:{4 * p}' for k in range(5)]], check=True)          # quarter dBm; only a limit: the driver's table takes the lower one
        
        c = n[0]; t = time.time(); go.set(); time.sleep(.4); regs = {}; [regs.update(rr(*x)) for x in SETS]; q = time.time(); lv = level(q - .2, q - .02); go.clear(); time.sleep(.3)
        res.append(dict(dbm=p, level=lv, regs=regs, packets=n[0] - c)); say(p, 'dBm', 'level', *lv, f'{n[0] - c} packets in {q - t:.1f} s,', n[1], 'refused')
    rc = 0
except (RuntimeError, OSError, subprocess.SubprocessError) as e: say('STOPPED', repr(e))
finally:
    go.clear(); quit_.set(); signal.alarm(0)
    if rx: rx.stop()
    json.dump(res, open(OUT + '/gain4.json', 'w'))
if len(res) == len(LEVELS) * ROUNDS:
    for k in res[0]['regs']:
        V = [{int(o['regs'][k], 16) for o in res if o['dbm'] == p} for p in LEVELS]
        if all(len(v) == 1 for v in V) and len(set.union(*V)) > 1: say('follows', k, ' '.join(f'{min(v):08x}' for v in V))
sys.exit(rc)
