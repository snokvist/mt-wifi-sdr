# mt-wifi-sdr evidence (FINDINGS "TX"), results.txt item 101.
# Receive only. Polls PHY receive counters and status words in SDR mode at 5805 MHz, with the MAC receiver on and off (ARB_SCR 0x820e3000 bit 9).   idle_poll.py OUT.npz IDLE_S
import fcntl, os, struct, sys, time
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'; R = [0x83081010, 0x83081014, 0x83081028, 0x8308102c, 0x83080064, 0x83080040, 0x8300d00c]; ARB = 0x820e3000
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', 5805000000)); ph = os.open(D + 'phy', os.O_RDWR)
def op(a, clr=0, st=0):
    os.write(ph, f'{a:x} {clr:x} {st:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
def poll(secs):
    T, V = [], []; end = time.monotonic() + secs
    while time.monotonic() < end: T.append(time.monotonic()); V.append([op(a) for a in R])
    return np.array(T), np.array(V, dtype=np.uint32)
def show(name, t, v):
    print(f'{name}: {len(t)} polls, {np.diff(t).mean() * 1e3:.2f} ms apart')
    for k, a in enumerate(R):
        x = v[:, k]; hi, lo = (x >> 16).astype(int), (x & 0xffff).astype(int); u, n = np.unique(x, return_counts=True); dh, dl = (np.diff(q) % 65536 for q in (hi, lo)); s = t[-1] - t[0]
        print(f'  {a:#x}: {len(u)} values' + (' ' + ' '.join(f'{p:#x}:{c}' for p, c in sorted(zip(u, n), key=lambda z: -z[1])[:4])) + (f'; [31:16] {dh.sum() / s:.1f}/s, [15:0] {dl.sum() / s:.1f}/s' if a >> 8 == 0x830810 else ''))
out = {}; arb = op(ARB); print(f'ARB_SCR {arb:#010x}')
try:
    for k in range(3):
        for name, c, s in (('on', 0x200, 0), ('off', 0, 0x200)):
            got = op(ARB, c, s); assert bool(got & 0x200) == (name == 'off'), hex(got); time.sleep(0.05); t, v = poll(8); out[f't-{name}{k}'], out[f'v-{name}{k}'] = t, v; show(f'MAC receiver {name} {k + 1}', t, v)
finally: print(f'ARB_SCR put back: {op(ARB, 0x200, 0) == arb}')
t, v = poll(float(sys.argv[2])); out['t-idle'], out['v-idle'] = t, v; show('idle, receiver on', t, v); np.savez_compressed(sys.argv[1], regs=np.array(R), **out)
