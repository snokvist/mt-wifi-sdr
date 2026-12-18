# hold WFDMA in reset across a WFSYS reset (no driver bound); bounded waits, every step checked
import mmap, os, struct, sys, time
fd = os.open('/sys/bus/pci/devices/0000:02:00.0/resource0', os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x100000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
rd = lambda o: struct.unpack('<I', m[o:o + 4])[0]
def wr(o, v): m[o:o + 4] = struct.pack('<I', v)
def until(f, ms):
    end = time.time() + ms / 1e3
    while time.time() < end:
        if f(): return True
        time.sleep(0.001)
    return f()
if rd(0xe0010) == 0xffffffff: sys.exit('card not readable')
wr(0xe0010, 2)                                            # driver own
if not until(lambda: not rd(0xe0010) & 4, 500): sys.exit(f'no driver own: {rd(0xe0010):08x}')
GLO, RST, REMAP, WF = 0xd4208, 0xd4100, 0xfe24c, 0x40140
wr(GLO, rd(GLO) & ~5)
print('DMA idle:', until(lambda: not rd(GLO) & 0xa, 200), f'glo {rd(GLO):08x}')
old = rd(REMAP); wr(REMAP, old & 0xffff0000 | 0x1800); rd(REMAP)
v = rd(WF)
if v in (0xffffffff, 0xdead0003): wr(REMAP, old); sys.exit(f'WFSYS register unreadable: {v:08x}')
wr(RST, rd(RST) & ~0x30); print(f'WFDMA held in reset: {rd(RST):08x}')
wr(WF, v & ~1); time.sleep(0.05); wr(WF, rd(WF) | 1)      # 50 ms: the stock driver's own pulse width
print('WFSYS ready:', until(lambda: rd(WF) & 0x10, 500), f'{rd(WF):08x}')
wr(0xd420c, 0xffffffff); wr(0xd4280, 0xffffffff)          # ring pointers, as the driver does at init
wr(RST, rd(RST) | 0x30); print(f'WFDMA released: {rd(RST):08x}')
wr(REMAP, old); print(f'PDA {rd(0x2808):08x} {rd(0x280c):08x} {rd(0x2820):08x}')
