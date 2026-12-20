# mt-wifi-sdr evidence, eval.py OUT SHORT LONG : for a recording of rates.py: what the 8812BU got of each series (contents compared), and the spectrum of each from the other 8812BU's recording (40 MS/s around 5795 MHz)
import json, os, sys, zlib, numpy as np
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from rec import Rec, spec, band, NB
SHORT, LONG = int(sys.argv[2]), int(sys.argv[3]); O = sys.argv[1]; J = json.load(open(O + '/log.json')); m = dict(J['marks']); names = [w for w, _ in J['marks']]; G = {}; bad = twice = other = tail = 0; CHIP = {'HT': 12, 12: 4, 24: 6, 48: 8, 72: 9, 96: 10, 108: 11}
def want(k, size): n = size - 28; b = bytes.fromhex('aaaa0300000088b5') + k.to_bytes(4, 'little'); return b + np.random.default_rng(k).bytes(n - len(b))
for l in open(O + '/chip.jsonl'):
    if not l.startswith('{"ev":"rx.frame"'): continue
    e = json.loads(l); b = bytes.fromhex(e['body']); k = int.from_bytes(b[8:12], 'little')
    size = 200 if k < 100 else SHORT if (k - 100) % 2 == 0 else LONG; w = want(k, size)
    if e['crc']:
        c = zlib.crc32(bytes.fromhex('08000000' + 'ff' * 6 + '025605050505' * 2) + ((k & 0xfff) << 4).to_bytes(2, 'little') + w) ^ int.from_bytes(b[len(w):len(w) + 4], 'little')     # rates.py's frame
        bad += 1; tail += b[:len(w)] == w and c & 0x3fffffff == 0; continue
    if b[:len(w)] != w: other += 1; continue
    twice += k in G; G[k] = e
print(f'8812BU: {len(G)} frames right byte for byte, {bad} with a wrong checksum ({tail} of them right but for the checksum\'s last two bits), {other} with other contents, {twice} twice')
r = Rec(O); q0 = np.mean([spec(r.z(k)) for k in range(*np.searchsorted(r.t[:r.n], [m['on'] - .6, m['on']]), 4)], 0)
for k0, n, kind, v in J.get('sent', []):
    g = [k for k in range(k0, k0 + n) if k in G]; a = m[f'{kind} {v}']; i, j = np.searchsorted(r.t[:r.n], [a, a + .6]); S = []
    for k in range(i, j):
        z = r.z(k); p = 10 * np.log10((np.abs(z.reshape(64, -1)) ** 2).mean(1).min() + 1e-12)
        if p > -45: S.append((p, spec(z)))
    t = f'{kind} {v}: {SHORT} bytes {sum((k - k0) % 2 == 0 for k in g)} of {n // 2}, {LONG} bytes {sum((k - k0) % 2 == 1 for k in g)} of {n // 2}, rates {sorted({G[k]["rate"] for k in g})} (asked {CHIP["HT"] + v if kind == "HT" else CHIP[v]})'
    if g: t += f', SNR {np.median([G[k]["snr"] for k in g], 0).tolist()}'
    if S:
        top = max(x for x, _ in S); P = np.median([s for x, s in S if x > top - 8], 0) / np.log(2); M = band(P, 10e6, 2.5e6); t += f'; {len(S)} banks: {M:.1f} dBFS, 5 MHz below {band(P, 5e6, 2.5e6) - M:.1f} dB, above {band(P, 15e6, 2.5e6) - M:.1f} dB (noise {band(q0, 15e6, 2.5e6) - M:.1f})'
    print(t)
