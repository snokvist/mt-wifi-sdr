import json,os,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); C=json.load(open(O+'/chip.json')); W=np.load(O+'/W.npy'); bad=np.array([c[2]>-35 for c in C]); FS=20e6; n=1<<13; db=lambda x:10*np.log10(np.maximum(x,1e-20)); RATE=16e6/3
def spec(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; w=np.hanning(n); return (abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2).mean(0)/(w**2).sum()/n
if __name__=='__main__':
    with Pool(6) as P: F=np.array(P.map(spec,M))
    f=(np.fft.fftfreq(n,1/FS)-5e6-50e3+10e6)%20e6-10e6; A,B=F[~bad].mean(0),F[bad].mean(0); print('good',(~bad).sum(),'poor',bad.sum())
    e=np.arange(-8.5e6,9.6e6,.5e6)
    for a in e:
        m=(f>=a)&(f<a+.5e6); print(f'{a/1e6:+5.1f}..{a/1e6+.5:+5.1f} MHz: good {db(A[m].sum()):6.1f}  poor {db(B[m].sum()):6.1f}  {db(B[m].sum())-db(A[m].sum()):+5.1f}', 'spread within good %.1f, poor %.1f'%tuple(db(F[q][:,m].sum(1)).std() for q in (~bad,bad)))
    # what differs in the A-die before the start?
    Rf=np.array([m['rf'] for m in M]); W_=[(p,r) for p in (0,1) for r in list(range(0,0x700,4))+list(range(0xb00,0x1000,4))]; hits=[]
    for i,(p,r) in enumerate(W_):
        for b in range(32):
            v=(Rf[:,i]>>b)&1; 
            if 5<v.sum()<45: c=abs(np.corrcoef(v,bad)[0,1]); hits.append((c,p,hex(r),b))
    print('A-die bits before the start that go with it:',sorted(hits,reverse=True)[:6])
    g=np.array([m['t0'] for m in M]); print('order:',''.join('x' if b else '.' for b in bad)); print('stream length, ms:',[round(1e3*(m['t1']-m['t0'])) for m in M][:10])
