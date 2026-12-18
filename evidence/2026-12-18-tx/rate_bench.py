# receive briefly at a rate, stop, then time DC-word stores (tone off)
import fcntl, os, struct, sys, time
rate = int(sys.argv[1])
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, 0x40045306, struct.pack('<I', 0)); fcntl.ioctl(fd, 0x40085301, struct.pack('<II', rate, 5805))
t = time.time()
while time.time() - t < 0.3:
    os.read(fd, 1 << 20)
fcntl.ioctl(fd, 0x5302); os.close(fd)
B = '/sys/kernel/debug/mt7921_sdr/bench'
open(B, 'w').write('8308fc08 0 4096 0ffe0c00')
c = int(open(B).read())
print(f'after {rate} MS/s RX: DC store {c / 65536:.2f} cycles')
