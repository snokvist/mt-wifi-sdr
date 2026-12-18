# mt-wifi-sdr evidence (FINDINGS "TX"): does switching the MAC receiver off (ARB_SCR 0x820e3000 bit 9) keep the transmitter on? Short bursts in turn, with and without.
#   sudo python3 -I rxoff_ab.py RXTEST OUTDIR FILE.cs16 PAIRS SECONDS      TRANSMITS: 5805 MHz, lowest power, owner-approved tests only. DRY=1: no card, only the order and the timing
# PROVOKE=1: an RST_CTRL pulse right before every burst, as the driver does after one: it wakes the receiver (rx_wake.py).
# Order ABBA. The receiver is switched on again after every burst and left alone for 0.5 s: switching it on wakes it for ~0.1 s. Records with the 8812BU on bus 8.
# Writes OUTDIR/bursts.json for settle.py. Stops at the first error.
import importlib.util, json, os, re, signal, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); rxt, out, f, n, secs = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), float(sys.argv[5]); DRY = 'DRY' in os.environ
sp = importlib.util.spec_from_file_location('sdr_tx', HERE + '/../../tools/sdr_tx.py'); tx = importlib.util.module_from_spec(sp); sp.loader.exec_module(tx)
RATE, ARB, OFF = 5e6, 0x820e3000, 0x200; assert secs <= 1 and n <= 100
data = open(f, 'rb').read(int(RATE * secs) * 4); assert len(data) == int(RATE * secs) * 4
reg = [0xf0007100]; ph = None if DRY else os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR)
def arb(clr=0, st=0):
    if DRY: reg[0] = reg[0] & ~clr | st; return reg[0]
    os.write(ph, f'{ARB:x} {clr:x} {st:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def pulse():
    if not DRY:
        for v in (0x38048, 0): os.write(ph, f'83080014 ffffffff {v:x}'.encode())
def burst():
    if DRY: time.sleep(0.01); return dict(played=len(data) // 4, us=int(secs * 1e6), end=1, late=0, ring_low=0, restarts=0, errno=0)
    return tx.burst(data, RATE)
p = None; done = []; rc = 0; first = arb(); assert not first & OFF, hex(first)
if not DRY:
    p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', str(round(2 * n * (secs + 1) + 10)), '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ok = threading.Event(); threading.Thread(target=lambda: [ok.set() for ln in p.stdout if '"streaming"' in ln], daemon=True).start()
    if not ok.wait(15): p.kill(); sys.exit('receiver not streaming')
try:
    for k in range(2 * n):
        off = k % 4 in (1, 2); time.sleep(0.02 if DRY else 0.5)
        if p and p.poll() is not None: print('recording over before burst', k); rc = 1; break
        if 'PROVOKE' in os.environ: pulse()
        a = arb(0, OFF) if off else arb(); t0 = time.time(); r = burst(); t1 = time.time(); b = arb(); arb(OFF, 0)
        log = ' '.join(f'{x} {y}' for x, y in r.items()); done.append(dict(name='receiver off' if off else 'receiver on', rxoff=off, rate=RATE, t0=t0, t1=t1, us=r['us'], played=r['played'], end=r['end'], log=log))
        print(f"{k:3d} {done[-1]['name']:12s} {log}", flush=True)
        if r['errno'] or r['end'] != 1 or bool(a & OFF) != off or bool(b & OFF) != off: print(f'stopped: error, or the receiver bit did not stay ({a:#x}, {b:#x})'); rc = 1; break
finally:
    arb(OFF, 0); print('ARB_SCR back:', arb() == first)
    if p:
        if p.poll() is None: p.send_signal(signal.SIGINT)
        p.wait(timeout=90)
    json.dump(done, open(out + '/bursts.json', 'w'))
for off in (False, True):
    q = [int(re.search(r'restarts (\d+)', c['log'])[1]) for c in done if c['rxoff'] == off]; print(f"receiver {'off' if off else 'on'}: {len(q)} bursts, {sum(x > 0 for x in q)} bad starts, restarts {sorted(q, reverse=True)[:12]}")
sys.exit(rc)
