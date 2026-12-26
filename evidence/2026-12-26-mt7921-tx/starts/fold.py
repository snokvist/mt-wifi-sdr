import json,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=[m for m in json.load(open(O+'/far/many.json')) if m['mode']=='p']; FS=20e6; n=256; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; quiet=(f>5.0e6)&(f<9.6e6); on=(abs(f)<2.2e6)&(abs(f)>.3e6); STEP=256*24.00390625/128e6
def one(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); h=128; k=(len(z)-n)//h; ix=np.arange(k)[:,None]*h+np.arange(n); F=abs(np.fft.fft(z[ix]*w,axis=1))**2; q=F[:,quiet].sum(1); s=F[:,on].sum(1); T=(np.arange(k)*h+n/2)/FS; sm=np.convolve(s,np.ones(17)/17,'same'); p=sm>np.percentile(sm,95)*.4; r=q[p]/s[p].mean(); t=T[p]; best=(0,8)
    for N in np.arange(7.9,8.1,.0005):
        c=sum(abs(((r-r.mean())@np.exp(-2j*np.pi*j*t/(N*STEP)))/len(r))**2 for j in (1,2,3))
        if c>best[0]: best=(c,N)
    ph=(t/(best[1]*STEP)*8)%8; return best[1],np.array([r[(ph>=a)&(ph<a+.5)].mean() for a in np.arange(0,8,.5)])
if __name__=='__main__':
    with Pool(6) as P: R=P.map(one,M)
    ref=R[0][1]; S=[]
    for N,h in R: k=max(range(16),key=lambda k:np.corrcoef(np.roll(h,k),ref)[0,1]); S.append(np.roll(h,k))
    S=np.array(S); print('period, steps:',np.round([a for a,_ in R],3)[:8]); print('noise by phase, half cycles, all lined up (dB):',' '.join(f'{x:.1f}' for x in 10*np.log10(S.mean(0)))); print('spread:',' '.join(f'{x:.1f}' for x in (10*np.log10(S)).std(0)))
