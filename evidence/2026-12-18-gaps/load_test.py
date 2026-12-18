#!/usr/bin/env python3
"""Do the card's 1 ms pauses depend on what the PC does? 10 s streams (40 MS/s, both chains) in turn, the order rotated each round:
idle; 8 compilers; direct reads of FILE (it was on a tmpfs, so memory, not the SSD). Run as root: load_test.py ROUNDS SRC_DIR FILE FLAGS..."""
import fcntl, os, select, signal, struct, subprocess, sys, time
rounds, src, big, flags = int(sys.argv[1]), sys.argv[2], sys.argv[3], ' '.join(sys.argv[4:]); secs = 10
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); buf = bytearray(1 << 20); p = select.poll(); p.register(fd, select.POLLIN)
os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(1))
CMD = {'compile': f'for i in 1 2 3 4 5 6 7 8; do (while :; do g++ -std=gnu++20 -O2 {flags} -c {src}/receiver.cpp -o /dev/null 2>/dev/null; done) & done; wait', 'read': f'while :; do dd if={big} of=/dev/null bs=4M iflag=direct 2>/dev/null; done'}
def normal(): os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0))
def stream(load):
    c = subprocess.Popen(['bash', '-c', CMD[load]], start_new_session=True, preexec_fn=normal) if load else None
    time.sleep(0.5)
    try:
        fcntl.ioctl(fd, 0x40085301, struct.pack('II', 40, 5190)); end = time.monotonic() + secs; n = 0
        while time.monotonic() < end:
            if not p.poll(1000): raise SystemExit('no samples for 1 s: stopping here')
            n += os.readv(fd, [buf])
        i = struct.unpack('<QQQ7I4x', fcntl.ioctl(fd, 0x80385303, bytes(56))); fcntl.ioctl(fd, 0x5302)
        while os.readv(fd, [buf]) > 0: pass
    finally:
        if c: os.killpg(c.pid, signal.SIGKILL); c.wait()
    return n / secs / 320e6, i[2], i[3], i[4]
fcntl.ioctl(fd, 0x40045306, struct.pack('I', 2)); fcntl.ioctl(fd, 0x40105304, struct.pack('IIIi', 1, 4, 2, 0))
A = [(None,), ('compile',), ('read',)]; since = time.time(); order = []; res = []
try:
    for k in range(rounds):
        for a in A[k % 3:] + A[:k % 3]: res.append(stream(*a)); order.append(a)
finally:
    time.sleep(0.5)
    log = subprocess.run(['journalctl', '-k', '-o', 'cat', '--since', f'@{since}'], capture_output=True, text=True).stdout
    st = [int(l.split('max poll ')[1].split()[0]) for l in log.splitlines() if 'sdr: stream stopped' in l]
    print(f'{len(st)} streams logged, {len(order)} run')
    for a in A:
        v = [(x, r) for x, o, r in zip(st, order, res) if o == a]; long = sorted((x for x, _ in v if x > 50), reverse=True)
        print(f'{a[0] or "idle"}: {len(v)} streams of {secs} s, {sum(r[3] for _, r in v)} device gaps, {sum(r[1] for _, r in v)} B dropped by the host; {len(long)} with a pause over 50 us: {long}')
