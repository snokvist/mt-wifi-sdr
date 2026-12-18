# mt-wifi-sdr evidence (FINDINGS "Two chains at once"). Reads the words of a stock PHY dump (ADDR VALUE
# lines, adie_scan.sh PHY=...) in SDR mode at the same channel and prints the ones that differ.
# usage: python3 -I phy_now.py MHZ STOCK_A STOCK_B > diff.txt
import fcntl, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_scan as L                                                     # noqa: E402
mhz = int(sys.argv[1])
a = dict(l.split() for l in open(sys.argv[2]))
b = dict(l.split() for l in open(sys.argv[3]))
fd = os.open('/dev/mt7921_sdr', os.O_RDONLY)
fcntl.ioctl(fd, L.START, struct.pack('<II', 40, mhz)); fcntl.ioctl(fd, L.STOP)
while os.read(fd, 1 << 20):
    pass
os.close(fd)
n = 0
for k in a:
    if a[k] != b.get(k):
        continue                                    # moves on its own in stock
    v = L.phy(int(k, 16))
    if v != int(a[k], 16):
        print(f'{k} stock {a[k]} sdr {v:08x}'); n += 1
print(f'# {n} differ', file=sys.stderr)
