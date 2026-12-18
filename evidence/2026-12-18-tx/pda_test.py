import mmap, os, struct, sys
import numpy as np
D = '/sys/kernel/debug/mt7921_sdr/'
fd = os.open('/sys/bus/pci/devices/0000:02:00.0/resource0', os.O_RDONLY | os.O_SYNC)
m = mmap.mmap(fd, 0x100000, mmap.MAP_SHARED, mmap.PROT_READ)
def dlm(addr, words):
    open(D + 'copy', 'w').write(f'{addr:x} {words}')
    return np.frombuffer(bytes(m[0x83c00:0x83c00 + 4 * words]), '<u4')
addr, ln, seed = int(sys.argv[1], 16), int(sys.argv[2], 16), int(sys.argv[3], 16)
pat = ((seed + np.arange(ln // 4, dtype=np.uint64) * 0x9e3779b1) & 0xffffffff).astype('<u4')
before = dlm(addr, ln // 4)
print('before: matches pattern', int(np.sum(before == pat)), 'of', len(pat), ' first', ' '.join(f'{x:08x}' for x in before[:4]))
open(D + 'pda', 'w').write(f'{addr:x} {ln:x} {seed:x}')
after = dlm(addr, ln // 4)
print('after:  matches pattern', int(np.sum(after == pat)), 'of', len(pat), ' first', ' '.join(f'{x:08x}' for x in after[:4]))
