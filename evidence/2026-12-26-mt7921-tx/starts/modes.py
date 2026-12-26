import json,sys,os,numpy as np
from multiprocessing import Pool
sys.argv=[sys.argv[0],sys.argv[1]]; O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); FS=20e6; n=1024; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; quiet=((abs(abs(f)-2.75e6)<.15e6)|((f>5.0e6)&(f<9.6e6))); on=(abs(f)<2.2e6)&(abs(f)>.3e6)
def one(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; F=abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2; q=F[:,quiet].sum(1); s=F[:,on].sum(1); p=s>np.percentile(s,95)*.25; p&=np.r_[False,p[:-1]]&np.r_[p[1:],False]; return 10*np.log10(np.median(q[p])/np.median(s[p]))
if __name__=='__main__':
    with Pool(6) as P: R=P.map(one,M)
    G={}
    for m,r in zip(M,R): G.setdefault((m['g'],m.get('mode','n')),[]).append(r)
    for (g,mo),v in G.items(): print(f'group {g:2d} {mo}:',' '.join(f'{x:6.1f}' for x in v),' ',''.join('X' if x>-16 else '.' for x in v))
    for mo in sorted({k[1] for k in G}): v=[x for k,y in G.items() if k[1]==mo for x in y]; print(mo,'poor',sum(x>-16 for x in v),'of',len(v))
