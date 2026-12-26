# The MT7922 with the same packets, SECS at 5825 MHz, lowest strength. TRANSMITS unless tx_dry; needs the owner's OK each time.   python3 -I near7.py TOOLS SECS KHZ dry|air
import json, os, sys; H = os.path.dirname(os.path.abspath(__file__)); TOOLS, SECS, KHZ, MODE = sys.argv[1:5]; sys.path[:0] = [H, TOOLS]; import numpy as np, sdr_tx as T, mix7; from scipy.signal import upfirdn
P = '/sys/module/mt7921e/parameters/'; G = '/sys/kernel/debug/mt7921_sdr/tx_dry'
if (open(P + 'sdr_tx').read().strip() == 'N') != (MODE == 'dry'): sys.exit('SDR mode is not as it should be')
if MODE == 'dry': open(G, 'w').write('Y')
r = T.ratio(5e6, 7530000); h = T.Shaper(r).h.astype(np.float32) * 32767
def shape(x): y = upfirdn(h, x.astype(np.complex64), r.numerator, r.denominator).view(np.float32); return np.clip(np.rint(y), -32767, 32767).astype('<i2').tobytes()
os.sched_setaffinity(0, T.quiet_cpus()); q = T.stream(mix7.paced(shape, 9, float(KHZ), float(SECS)), int(5e6 * r), 0, mhz=5825); print(json.dumps(q)); sys.exit(q['end'] != 1 or q['cuts'] > 0)
