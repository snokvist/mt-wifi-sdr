# mt-wifi-sdr evidence: as width.py, other registers: the unknown bits of the TX filter's control word 0x8300d030, the A-die's converter class 0xb00 / 0xb04 (codes as in n0p/mt7921-re notes/06, 11) and the
# narrow class codes 4, 5 and 6 of 0x83081000 [27:24]. 10 x 1 s, the riskier ones last.
#   sudo DRY=1 python3 -I modes.py send RXTEST OUTDIR TOOLS_DIR     nothing on air: SDR mode up WITHOUT SDR_TX, tx_dry=Y
#   sudo python3 -I modes.py send ...                               TRANSMITS 10 x 1 s once. Needs the owner's OK each time.
#   python3 -I modes.py eval OUTDIR
import importlib.util, os, sys
s = importlib.util.spec_from_file_location('w', os.path.dirname(os.path.abspath(__file__)) + '/width.py'); W = importlib.util.module_from_spec(s); a, sys.argv = sys.argv, ['x']
try: s.loader.exec_module(W)
except IndexError: pass
sys.argv = a; phy, rf = W.C.phy, W.rf
PHY, RF = (W.MODE, W.MODE1, 0x8300d030), ((0, 0xb00), (1, 0xb00), (0, 0xb04), (1, 0xb04))
conv = lambda b, c, d: {3: (0x3f000000, b << 24), 4: (0x3f000000, b << 24), 5: (0x1f0000c0, c << 24 | d << 6), 6: (0x1f0000c0, c << 24 | d << 6)}
cls = lambda n: {0: (0x0f000000, n << 24), 1: (0x0f000000, n << 24)}
W.SETS = [('normal', {}), ('filter control bit 4 off', {2: (0x10, 0)}), ('filter control bit 6 off', {2: (0x40, 0)}), ('filter control bit 7 off', {2: (0x80, 0)}),
          ('A-die converter class of 80 MHz', conv(0x20, 0x1f, 2)), ('A-die converter class halved', conv(8, 7, 0)), ('class 4', cls(4)), ('class 5', cls(5)), ('class 6', cls(6)), ('normal again', {})]
W.SETS = [(n, dict(ch=c)) for n, c in W.SETS]
W.state = lambda: [phy(r) for r in PHY] + [rf(*r) for r in RF]
def want(home, ch):
    h = list(home)
    for k, (m, v) in ch.items(): h[k] = h[k] & ~m | v
    return h
def put(v):
    n = W.state()
    for k, r in enumerate(PHY):
        if n[k] != v[k]: phy(r, 0xffffffff, v[k])
    for k, r in enumerate(RF, len(PHY)):
        if n[k] != v[k]: rf(*r, v[k])
    return W.state() == v
W.want, W.put = want, put
dict(send=W.send, eval=W.ev)[sys.argv[1]]()
