# mt-wifi-sdr evidence (FINDINGS "TX"), results.txt 108-109: provoked 1 s bursts, two receive captures after each.   sudo python3 -I rx_after_tx.py RXTEST OUTDIR FILE.cs16
# TRANSMITS: 5805 MHz, lowest power, owner-approved tests only. Evaluate the recording with rearm_ab.py eval.
import fcntl, importlib.util, json, os, signal, struct, subprocess, sys, threading, time
import numpy as np
rxt, out, f = sys.argv[1:4]; R = os.path.dirname(os.path.abspath(__file__)) + '/../..'; sp = importlib.util.spec_from_file_location('t', R + '/tools/sdr_tx.py'); T = importlib.util.module_from_spec(sp); sp.loader.exec_module(T); ph = os.open('/sys/kernel/debug/mt7921_sdr/phy', os.O_RDWR)
def op(a, c=0, s=0): os.write(ph, f'{a:x} {c:x} {s:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
sx = lambda v: np.where(v >= 8192, v.astype(np.int32) - 16384, v.astype(np.int32))
def cap(name):
    fd = os.open('/dev/mt7921_sdr', os.O_RDONLY); fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0)); fcntl.ioctl(fd, 0x40085301, struct.pack('<II', 40, 5805)); b = bytearray(); t = time.time()
    while time.time() - t < 0.5: b += os.read(fd, 4 << 20)
    fcntl.ioctl(fd, 0x5302)
    while os.read(fd, 4 << 20): pass
    os.close(fd); w = np.frombuffer(bytes(b[:len(b) // 4 * 4]), '<u4')[20000:]; p = (sx((w >> 16) & 0x3fff).astype('f4') ** 2 + sx(w & 0x3fff).astype('f4') ** 2) / 2
    z = np.r_[0, (w == 0).astype(np.int8), 0]; e = np.flatnonzero(np.diff(z)); run = (e[1::2] - e[::2]) if len(e) else np.array([0]); s = len(p) // 10; med = [float(np.sqrt(np.median(p[i * s:(i + 1) * s]))) for i in range(10)]
    print(f'  {name}: rms {np.sqrt(p.mean()):6.1f}, median level per 50 ms', ' '.join(f'{x:.0f}' for x in med), f'; zero words {np.mean(w == 0) * 100:.2f} %, longest run {run.max()}', flush=True)
cap('before any burst'); cap('again')
p = subprocess.Popen([rxt, '--pid', '0xb812', '--bus', '8', '--port', '1', '--freq', '5800000000', '--rate', '2', '--gain', '0', '--seconds', '60', '--rec', out + '/bus8', '--rec-format', 'u64'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
ok = threading.Event(); threading.Thread(target=lambda: [ok.set() for l in p.stdout if '"streaming"' in l], daemon=True).start(); done = []
if not ok.wait(15): p.kill(); sys.exit('receiver not streaming')
data = open(f, 'rb').read(5000000 * 4)
try:
    for k in range(10):
        op(0x83080014, 0xffffffff, 0x38048); op(0x83080014, 0xffffffff, 0); t0 = time.time(); r = T.burst(data, 5e6); t1 = time.time(); log = ' '.join(f'{a} {b}' for a, b in r.items()); print(k, log, flush=True)
        done.append(dict(name='provoked 1 s', arm=True, rate=5e6, t0=t0, t1=t1, us=r['us'], played=r['played'], end=r['end'], log=log))
        if r['errno'] or r['end'] != 1: break
        cap('first after it'); cap('second      ')
finally:
    if p.poll() is None: p.send_signal(signal.SIGINT)
    p.wait(timeout=90); json.dump(done, open(out + '/bursts.json', 'w'))
