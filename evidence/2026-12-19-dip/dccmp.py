# compares the PHY words of narrow and wide starts (dcreg.py's files): bits constant within each kind and different between them
import glob, json, sys
A = [int(x, 16) for x in open(sys.argv[1])]; D = [json.load(open(f)) for f in sorted(glob.glob(sys.argv[2] + '/s*.json'))]
for d in D: print('wide  ' if d['wide'] else 'narrow', d['dip'])
W = [x for d in D if d['wide'] for x in (d['A'], d['B'])]; K = [x for d in D if not d['wide'] for x in (d['A'], d['B'])]
print(f'{len(W) // 2} wide, {len(K) // 2} narrow starts')
if W and K:
    n = 0
    for i, a in enumerate(A):
        w = [x[i] for x in W]; k = [x[i] for x in K]; cw = ck = 0xffffffff
        for x in w: cw &= ~(x ^ w[0])
        for x in k: ck &= ~(x ^ k[0])
        m = cw & ck & (w[0] ^ k[0]) & 0xffffffff
        if m: n += 1; print(f'  {a:08x} bits {m:08x}   wide', *(f'{x:08x}' for x in sorted(set(w))[:6]), '  narrow', *(f'{x:08x}' for x in sorted(set(k))[:6]))
    print(n, 'words with a bit that goes with the width')
    v = sum(len({x[i] for x in W + K}) > 1 for i in range(len(A))); print(v, 'of', len(A), 'words differ at all between the readings')
