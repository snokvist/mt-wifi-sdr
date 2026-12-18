# mt-wifi-sdr evidence (FINDINGS "TX"). Receive only: what wakes the MAC receiver at 5805 MHz?   sudo python3 -I rx_wake.py ROUNDS OUT.json
# Each trigger in turn, the order rotated each round; then the status words are polled for 0.3 s. Awake: any of them moved or left its usual value.
import fcntl, json, os, struct, sys, time
D = '/sys/kernel/debug/mt7921_sdr/'; ARB, RST = 0x820e3000, 0x83080014; fd = os.open('/dev/mt7921_sdr', os.O_RDWR); ph = os.open(D + 'phy', os.O_RDWR)
tune = lambda: fcntl.ioctl(fd, 0x40085305, struct.pack('<Q', 5805000000))
def op(a, clr=0, st=0): os.write(ph, f'{a:x} {clr:x} {st:x}'.encode()); return int(os.pread(ph, 32, 0).split()[1], 16)
tune(); time.sleep(0.5); arb, rst = op(ARB), op(RST); assert not arb & 0x200; print(f'ARB_SCR {arb:#x}, RST_CTRL {rst:#x}')
def rx(): op(ARB, 0, 0x200); time.sleep(0.02); op(ARB, 0x200, 0)
def pulse(): op(RST, 0xffffffff, 0x38048); op(RST, 0xffffffff, rst)          # what the driver does after every burst
def both(): op(ARB, 0, 0x200); pulse(); op(ARB, 0x200, 0)
T = [('nothing', lambda: None), ('receiver off and on', rx), ('RST_CTRL pulse', pulse), ('tune', tune), ('pulse with receiver off', both)]; res = {n: [] for n, _ in T}
try:
    for k in range(int(sys.argv[1])):
        for n, f in T[k % len(T):] + T[:k % len(T)]:
            time.sleep(0.25); f(); t0 = time.monotonic(); last = None; act = []; off = 0
            while (t := time.monotonic() - t0) < 0.3:
                c, s = op(0x8308102c), op(0x83080064)
                if (last is not None and c != last) or s != 0x4003fff: act.append(t)
                off += s == 0x68012fdf; last = c
            res[n].append((len(act), act[0] * 1e3 if act else 0, act[-1] * 1e3 if act else 0, off))
finally: print('registers back:', op(ARB, 0x200, 0) == arb, op(RST, 0xffffffff, rst) == rst)
json.dump(res, open(sys.argv[2], 'w'))
for n, r in res.items():
    a = [x for x in r if x[0] > 3]; e = sorted(x[2] for x in a); print(f"{n:24s} {len(r)} times, awake after {len(a)}; last movement, median {e[len(e) // 2] if e else 0:.0f} ms, latest {e[-1] if e else 0:.0f} ms; polls with the dropout value {sum(x[3] for x in r)} in {sum(x[3] > 0 for x in r)} tries")
