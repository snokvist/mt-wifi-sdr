# each stream's noise beside the packets in steps of 2.56 ms, cut into the 30.72 ms between two slips (their offset fitted): X poor, . good
import json,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); FS=20e6; n=512; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; quiet=(f>5.0e6)&(f<9.6e6); on=(abs(f)<2.2e6)&(abs(f)>.3e6); D=30.72; K=dict(u=1,v=2,w=4,y=8,z=5)
def one(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; F=abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2; q=F[:,quiet].sum(1); s=F[:,on].sum(1); p=s>np.percentile(s,95)*.25; p&=np.r_[False,p[:-1]]&np.r_[p[1:],False]
    t=(np.arange(k)+.5)[p]*n/FS*1e3; r=10*np.log10(q[p]/s[p].mean()); b=(t//2.56).astype(int); S=''.join(' ' if not (b==i).any() else 'X' if np.median(r[b==i])>-16 else '.' for i in range(b.max()+1)); best=None
    for o in np.arange(0,D,.32):
        g=((t+o)//D).astype(int); c=sum(((r[g==i]-r[g==i].mean())**2).sum() for i in set(g))
        if best is None or c<best[0]: best=(c,o)
    g=((t+best[1])//D).astype(int); L=[float(np.median(r[g==i])) for i in sorted(set(g)) if (g==i).sum()>.15*max((g==j).sum() for j in set(g))]; return S,L
if __name__=='__main__':
    with Pool(6) as P: R=P.map(one,M)
    T={}
    for m,(S,L) in zip(M,R):
        k=K.get(m['mode'],0); x=[v>-16 for v in L]; fl=sum(a!=b for a,b in zip(x,x[1:])); T.setdefault(k,[]).append((fl,len(x)-1,x[0])); print(m['g'],m['s'],f'slip {k}',S,' '.join(f'{v:.1f}' for v in L))
    for k,v in sorted(T.items()): print(f'== slip {k}: {len(v)} streams, changed state at {sum(a for a,_,_ in v)} of {sum(b for _,b,_ in v)} slip times; every time {sum(a==b for a,b,_ in v)}, never {sum(a==0 for a,_,_ in v)}; began poor {sum(c for _,_,c in v)}')
    sys.exit(0 if any(c or a for a,_,c in sum(T.values(),[])) else 3)
