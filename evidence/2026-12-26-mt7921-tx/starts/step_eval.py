# noise beside the packets in steps of 12.8 us (256 at 20 MS/s): fixed (n) against moving (p) phase; for p folded over 4 and 5 and 8 cycles of 48 us
import json,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); FS=20e6; n=256; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; quiet=(f>5.0e6)&(f<9.6e6); on=(abs(f)<2.2e6)&(abs(f)>.3e6); db=lambda x:10*np.log10(np.maximum(x,1e-12)); STEP=256*24.00390625/128e6
def one(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; F=abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2; q=F[:,quiet].sum(1); s=F[:,on].sum(1); T=(np.arange(k)+.5)*n/FS
    hi=np.percentile(np.convolve(s,np.ones(9)/9,'same'),95); p=np.convolve(s,np.ones(9)/9,'same')>hi*.4; r=q[p]/s[p].mean(); t=T[p]; best=(0,0)
    for N in np.arange(2,12.01,.01):
        c=abs((r-r.mean())@np.exp(-2j*np.pi*t/(N*STEP)))/len(r)/r.mean()
        if c>best[0]: best=(c,N)
    ph=(t/(best[1]*STEP))%1; H=[db(r[(ph>=a)&(ph<a+.125)].mean()) for a in np.arange(0,1,.125)]; return db(r.mean()),best,H
if __name__=='__main__':
    with Pool(6) as P: R=P.map(one,M)
    for m,(a,b,H) in zip(M,R): print(m['g'],m['s'],m['mode'],f'mean {a:6.1f} | strongest period {b[1]:5.2f} steps, depth {b[0]:.2f} |',' '.join(f'{h:.0f}' for h in H))
