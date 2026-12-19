import sys, itertools, numpy as np
sm=lambda p:10*np.log10(p.reshape(32,64).mean(1)+1e-30); F={n:np.load(f) for n,f in (x.split('=') for x in sys.argv[1:])}
for a,b in itertools.combinations(F,2):
    o=[]
    for r in (40,80,160):
        w=[]
        for k in F[a].files:
            if f'_{r}_' in k and k[0] in '56' and not k.startswith('2484') and k in F[b].files: d=(sm(F[a][k])-sm(F[b][k]))[2:30]; w.append(abs(d-np.median(d)).max())
        o.append(f'{r}: {max(w):.1f} / {np.median(w):.1f}')
    print(f'  {a:12s} {b:12s}','   '.join(o))
