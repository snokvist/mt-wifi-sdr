# As root, SDR mode up without SDR_TX:   python3 -I null.py TOOLS_DIR
# TRANSMITTER OFF: MT7921_SDR_TX_NULL: limits, kept over opens, not during a stream, and does the card play the words it should (the driver compares the sums)?
import errno, fcntl, os, struct, sys; import numpy as np
sys.path.insert(0, sys.argv[1]); import sdr_tx as T
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip() != 'N': sys.exit('would transmit')
D = '/sys/kernel/debug/mt7921_sdr/'; open(D + 'tx_dry', 'w').write('Y'); N = 0x4004530d
def io(fd, req, b):
    try: fcntl.ioctl(fd, req, b); return 'ok'
    except OSError as e: return errno.errorcode[e.errno]
fd = os.open('/dev/mt7921_sdr', os.O_RDWR); tune = lambda m: io(fd, T.TUNE, struct.pack('<Q', m * 1000000)); null = lambda i, q: io(fd, N, struct.pack('<hh', i, q))
print('6 GHz:', tune(6175), null(1, 1), '; 5805:', tune(5805), null(64 * 64, -64 * 64), null(64 * 64 + 1, 0), null(0, -4097), null(-32768, 0), null(38, -512))
print('during a stream:', io(fd, T.TX_START, struct.pack('<I', 5000000)), null(0, 0), io(fd, T.TX_STOP, bytes(24))); os.close(fd)
X = np.random.default_rng(1).integers(-32767, 32767, 2000000, dtype='<i2').tobytes(); X = X[:len(X) // 4 * 4]
for n in ((38, -512), (4096, 4096), (-4096, -4096), (0, 0)):
    fd = os.open('/dev/mt7921_sdr', os.O_RDWR); a = tune(5805), null(*n); os.close(fd); print(n, a, T.stream([X[k:k + 262144] for k in range(0, len(X), 262144)], 5e6), flush=True)
open(D + 'tx_dry', 'w').write('N')
