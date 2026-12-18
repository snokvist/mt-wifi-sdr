# fill or check SYSRAM 0x403c00..0x407bff (BAR0 0x83c00..0x87bff) with a known pattern: fill | check
import mmap, os, sys
import numpy as np
fd = os.open('/sys/bus/pci/devices/0000:02:00.0/resource0', os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x100000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
lo, hi = 0x83c00, 0x87c00
pat = (np.arange((hi - lo) // 4, dtype=np.uint32) * 0x9e3779b1 + 0x5a5a0000).astype('<u4')
if sys.argv[1] == 'fill':
    for i in range(0, len(pat), 256):
        m[lo + 4 * i:lo + 4 * (i + 256)] = pat[i:i + 256].tobytes()
got = np.frombuffer(bytes(m[lo:hi]), '<u4')
bad = np.flatnonzero(got != pat)
print(f'{sys.argv[1]}: {len(bad)} of {len(pat)} words differ' + (f', first at {0x400000 + 0x3c00 + 4 * bad[0]:08x}' if len(bad) else ''))
