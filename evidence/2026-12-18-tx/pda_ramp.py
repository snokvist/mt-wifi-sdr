# mt-wifi-sdr evidence (FINDINGS "TX"): repeated PDA re-arming with the corrected completion wait, ramped up; tone off.
# After each step all 64 KB are read back and the program is checked; stops at the first problem.
import mmap, os, subprocess, sys
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'
fd = os.open('/sys/bus/pci/devices/0000:02:00.0/resource0', os.O_RDONLY | os.O_SYNC)
m = mmap.mmap(fd, 0x100000, mmap.MAP_SHARED, mmap.PROT_READ)
def wr(name, text):
    f = os.open(D + name, os.O_WRONLY)
    try: os.write(f, text.encode())
    finally: os.close(f)
BASE, LEN = 0x02048000, 0x10000
def readback():
    out = []
    for o in range(0, LEN, 0x4000):
        wr('copy', f'{BASE + o:x} 4096'); out.append(bytes(m[0x83c00:0x87c00]))
    return np.frombuffer(b''.join(out), '<u4')
seed = 0x1000
for reps, chunk in ((2, 0x4000), (10, 0x4000), (100, 0x4000), (2, 0x1000), (10, 0x1000), (100, 0x1000), (100, 0x8000), (1000, 0x4000)):
    seed += 0x01010101
    wr('pda', f'{BASE:x} {LEN:x} {seed:x} {reps} {chunk:x}')
    pat = ((seed + np.arange(LEN // 4, dtype=np.uint64) * 0x9e3779b1) & 0xffffffff).astype('<u4')
    bad = int(np.sum(readback() != pat))
    wr('probe', '0'); alive = open(D + 'probe').read().startswith('1a400017')
    log = [l for l in subprocess.run(['dmesg'], capture_output=True, text=True).stdout.splitlines() if 'sdr: pda' in l and ' x ' in l][-1]
    us = int(log.split(':')[-1].split()[0])
    print(f'{reps:5d} laps, {chunk:5d}-byte chunks: {us} us = {reps * LEN / us:.0f} MB/s, {bad} wrong words, program {"alive" if alive else "DEAD"}', flush=True)
    if bad or not alive:
        sys.exit('stopping')
