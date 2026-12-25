# Time of a register access against the bus period, straight line through lower1/lower2/raise-*.txt. Run: python3 -I fit.py
import os, re
B = os.path.dirname(os.path.abspath(__file__))
names = ['PHY store', 'PHY load', 'DMA block store', 'SYSRAM store', 'SYSRAM load']
pts = {}
for f in ['lower1.txt', 'lower2.txt', 'raise-192.txt', 'raise-240.txt', 'raise-320.txt']:
    cur = None
    for l in open(os.path.join(B, f)):
        m = re.search(r'PHY store\s+([\d.]+) load\s+([\d.]+) \| DMA reg store\s+([\d.]+) \| SYSRAM store\s+([\d.]+) load\s+([\d.]+)', l)
        if m:
            cur = tuple(map(float, m.groups()))
        m = re.search(r'src0.*=\s+([\d.]+) MHz', l)
        if m and cur:
            pts.setdefault(round(float(m[1])), (float(m[1]), cur))
            cur = None
print('MHz   ' + '  '.join(f'{n:>15s}' for n in names) + '   ns')
for k in sorted(pts):
    print(f'{k:4d}  ' + '  '.join(f'{v:15.1f}' for v in pts[k][1]))
for i, n in enumerate(names):
    for lab, top in [('48-160 MHz', 161), ('48-320 MHz', 999)]:
        P = [(1000 / pts[k][0], pts[k][1][i]) for k in sorted(pts) if k <= top]
        mx = sum(x for x, _ in P) / len(P); my = sum(y for _, y in P) / len(P)
        a = sum((x - mx) * (y - my) for x, y in P) / sum((x - mx) ** 2 for x, _ in P); b = my - a * mx
        print(f'{n:15s} {lab}: {a:5.2f} clocks + {b:5.1f} ns, worst miss {max(abs(a * x + b - y) for x, y in P):.1f}; '
              + ', '.join(f'{m} MHz {a * 1000 / m + b:.1f}' for m in (320, 480)))
