import mmap, os, struct
fd = os.open('/sys/bus/pci/devices/0000:02:00.0/resource0', os.O_RDONLY | os.O_SYNC)
m = mmap.mmap(fd, 0x100000, mmap.MAP_SHARED, mmap.PROT_READ)
rd = lambda o: struct.unpack('<I', m[o:o+4])[0]
row = lambda n, o, k: print(f'{n:34s}' + ' '.join(f'{rd(o + 4 * i):08x}' for i in range(k)))
row('PDA 54000800', 0x2800, 10)
row('MCU DMA0 err/int 54000110', 0x2110, 5)
row('MCU DMA0 glo 54000200', 0x2200, 8)
row('MCU DMA0 RX0/RX1 54000500', 0x2500, 8)
row('host WFDMA glo d4200', 0xd4200, 8)
row('host FWDL ring16 d4400', 0xd4400, 4)
row('host WM ring17 d4410', 0xd4410, 4)
row('host RX0 d4500', 0xd4500, 4)
row('LPCTL e0010', 0xe0010, 1)
