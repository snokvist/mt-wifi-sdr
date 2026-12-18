# mt-wifi-sdr evidence, results.txt 111. The tune that fails halfway through a band change, and what the next one leaves (a test build whose debugfs fail_rf = N makes the N-th A-die
# write fail; not in the repo). Receive only.   sudo PHYS="the sdr_phy_band[] addresses, hex" python3 -I failtune.py
import errno, fcntl, os, select, struct, time
D = '/sys/kernel/debug/mt7921_sdr/'; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); rf = os.open(D + 'rf', os.O_RDWR); ph = os.open(D + 'phy', os.O_RDWR); buf = bytearray(1 << 20)
def tune(mhz):
    try: fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', mhz * 1000000)); return 'ok'
    except OSError as e: return errno.errorcode[e.errno]
def fail(n): open(D + 'fail_rf', 'w').write(str(n))
def rd(f, t): os.write(f, t.encode()); return int(os.pread(f, 32, 0).split()[1], 16)
PHY = [int(a, 16) for a in os.environ['PHYS'].split()]
def dump(): return {(p, r): rd(rf, f'{p:x} {r:x}') for p in (0, 1) for r in range(0, 0x1000, 4)} | {('phy', a): rd(ph, f'{a:x} 0 0') for a in PHY}
info = lambda: struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, 0x80385303, bytes(56)))
clean = {}; live = set()
for k in range(3):                                          # clean states, three times each way, to know which words move by themselves
    for m in (5995, 5190):
        assert tune(m) == 'ok'; d = dump()
        if m in clean: live |= {a for a in d if d[a] != clean[m][a]}
        else: clean[m] = d
print(f'{len(live)} of {len(d)} words move by themselves; 5190 and 5995 differ in {sum(clean[5190][a] != clean[5995][a] for a in d if a not in live)}')
diff = lambda m: [a for a, v in dump().items() if a not in live and v != clean[m][a]]
for frm, to in ((5190, 5995), (5995, 5190)):
    for n in (3, 30, 90, 150):
        assert tune(frm) == 'ok'; fail(n); r = tune(to); left = open(D + 'fail_rf').read().strip(); fail(0); half = len(diff(frm)); hz = info()[8]; a = tune(frm); x = diff(frm); b = tune(to); y = diff(to)
        print(f'{frm} -> {to}, write {n} fails: {r} (hook left {left}), {half} words off, frequency on record {hz}; back to {frm}: {a}, {len(x)} wrong {x[:4]}; then {to}: {b}, {len(y)} wrong {y[:4]}')
p = select.poll(); p.register(fd, select.POLLIN)
def run(s):
    t = time.monotonic() + s; n = 0
    while time.monotonic() < t:
        if p.poll(300): n += os.readv(fd, [buf])
    return n / s / 160e6
fcntl.ioctl(fd, 0x40045306, struct.pack('I', 0)); fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, 5190)); r0 = run(0.5); fail(2); a = tune(5230); fail(0); r1 = run(0.5); b = tune(5230); r2 = run(0.5); i = info()
print(f'while streaming: rate {r0:.2f}; a tune fails: {a}, rate {r1:.2f}; again: {b}, rate {r2:.2f}, now {i[8]} MHz, streaming {i[6]}'); fcntl.ioctl(fd, 0x5302)
