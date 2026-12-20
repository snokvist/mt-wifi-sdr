# mt-wifi-sdr evidence: the transmit filter set at bring-up, with the transmitter off (debugfs tx_dry). Is it still set after everything the driver does, and is receiving
# the same with and without it?   SDR mode up WITHOUT SDR_TX, then  sudo python3 -I firdry.py TOOLS_DIR      (firdry.py TOOLS_DIR found: only says what the registers hold)
import fcntl, os, signal, struct, subprocess, sys, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T, sdr_check as C
DEV, DBG = '/dev/mt7921_sdr', '/sys/kernel/debug/mt7921_sdr/'; CHAIN = 0x40045306
REGS = [c + r for c in (0x8300d000, 0x8301d000) for r in (0x30, 0x34, 0x38, 0x3c, 0x40, 0x44)]; SET = [0xd1, 0x80, 0, 0, 0, 0x100, 0xd1, 0, 0, 0, 0, 0x200]; FOUND = [0xd1, 0, 0, 0, 0, 0x200] * 2
bad = 0
def check(name, ok, msg=''):
    global bad
    bad += not ok; print(f'{time.strftime("%T")} {"ok  " if ok else "FAIL"} {name}{": " if msg else ""}{msg}', flush=True)
def phy(a, clr=0, val=0):
    with open(DBG + 'phy', 'w') as f: f.write(f'{a:x} {clr:x} {val:x}')
    return int(open(DBG + 'phy').read().split()[1], 16)
now = lambda: [phy(a) for a in REGS]
def same(name): v = now(); check(name, v == SET, '' if v == SET else ' '.join(map(hex, v)))
if sys.argv[2:] == ['found']: v = now(); check('both chains as the card comes up without the change', v == FOUND, ' '.join(map(hex, v))); sys.exit(bad)
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('SDR mode is up with SDR_TX=1: this would transmit')
open(DBG + 'tx_dry', 'w').write('Y')
same('set after bring-up')
fd = os.open(DEV, os.O_RDWR); tune = lambda mhz: fcntl.ioctl(fd, C.TUNE, struct.pack('<Q', int(mhz * 1e6)))
for m in (2412, 2484, 5180, 5500, 5805, 6145, 5825, 2437, 5805): tune(m); same(f'after tuning to {m} MHz')
def rx(rate, mhz, secs=.3, keep=8 << 20): fcntl.ioctl(fd, C.START, struct.pack('<II', rate, mhz)); r = C.stream(fd, secs, keep); i = C.info(fd); fcntl.ioctl(fd, C.STOP); return r, i
for chain in (0, 1, 2):
    fcntl.ioctl(fd, CHAIN, struct.pack('<I', chain))
    for rate in (40, 80): rx(rate, 5805); same(f'after receiving, chain setting {chain}, {rate} MS/s')
fcntl.ioctl(fd, CHAIN, struct.pack('<I', 0)); os.close(fd); data = bytes(4 * 500000)
r = T.burst(data, 5000000); same(f'after a single burst (end {r["end"]})'); r = T.stream([data] * 4, 5120000); same(f'after a stream (end {r["end"]}, {r["samples"]} samples)')
code = f"import sys,struct,fcntl,os;sys.path.insert(0,{sys.argv[1]!r});import sdr_tx as T;fd=os.open({DEV!r},2);fcntl.ioctl(fd,T.TUNE,struct.pack('<Q',5805000000));fcntl.ioctl(fd,T.TX_START,struct.pack('<I',5000000));print('on',flush=True)\nwhile 1: os.write(fd,bytes(400000))"
p = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE)
try: p.stdout.readline(); time.sleep(.2)                      # (no register can be read while a stream runs)
finally: p.kill(); p.wait()
end = time.time() + 5; fd = None
while True:                                                 # (busy until the killed sender's stream is over)
    try: fd = os.open(DEV, os.O_RDWR) if fd is None else fd; tune(5805); break
    except OSError:
        if time.time() > end: raise
        time.sleep(.02)
same('after a killed sender')
# receiving, in turns without and with the filter
def psd(mhz): (total, raw, *_), i = rx(40, mhz, .25); x = C.iq(bytes(raw[len(raw) // 2:]))[:1 << 20].reshape(-1, 256); return 10 * np.log10(np.median(np.abs(np.fft.fft(x * np.hanning(256), axis=1)) ** 2, 0).reshape(64, 4).mean(1)), i
for m in (5805, 2437):
    P = {0: [], 1: []}; drops = 0
    for k in range(8):
        on = k % 2; phy(0x8300d034, 0x07ff07ff, 0x80 if on else 0); phy(0x8300d044, 0x7ff, 0x100 if on else 0x200); v, i = psd(m); P[on].append(v); drops += i['drops'] + i['seq_gaps'] + i['dev_gaps']
    a, b = np.array(P[0]), np.array(P[1]); d = abs(np.median(b, 0) - np.median(a, 0)); own = abs(np.median(a[:2], 0) - np.median(a[2:], 0))
    check(f'receiving at {m} MHz, 40 MHz wide, without and with the filter', d.max() < max(.5, 2 * own.max()) and not drops, f'noise spectrum differs by {d.max():.2f} dB at most, between two halves without it {own.max():.2f}; drops and gaps {drops}')
same('at the end'); os.close(fd); print('all pass' if not bad else f'{bad} FAILED'); sys.exit(bad > 0)
