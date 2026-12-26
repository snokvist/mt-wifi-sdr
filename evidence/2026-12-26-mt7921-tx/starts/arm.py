import re,sys
from collections import defaultdict
exec(open('SCRATCH/stamp.py').read().split("st=[(n>-16)")[0])
G=defaultdict(list); A=defaultdict(set)
for m,n,(a,b) in zip(M,N,R): G[m['mode']].append(n); A[m['mode']]|={s%8 for _,ad,v,s in b if (ad,v)==('830ad4d0','111f1f01')}
bad=sum(n>-16 for n in N); mixed=0
for c in 'jklmoqstr':
    if c in G: v=G[c]; p=sum(x>-16 for x in v); mixed+=0<p<len(v); print(f"  arm {c} at cycle {sorted(A[c])}: {''.join('X' if x>-16 else '.' for x in v)}  {min(v):.1f} to {max(v):.1f} dB")
print(f'  poor {bad} of {len(N)}, settings mixed inside {mixed} of {len(G)}'); sys.exit(0 if bad else 3)
