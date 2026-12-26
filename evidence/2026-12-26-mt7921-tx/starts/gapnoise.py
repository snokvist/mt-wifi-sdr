import json,os,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); C=json.load(open(O+'/chip.json')); bad=np.array([c[2]>-35 for c in C]); FS=20e6; n=1024; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; quiet=((abs(abs(f)-2.75e6)<.15e6)|((f>5.0e6)&(f<9.6e6))); on=(abs(f)<2.2e6)&(abs(f)>.3e6); db=lambda x:10*np.log10(np.maximum(x,1e-14)); car=abs(f)<30e3
def one(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; Z=np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1); F=abs(Z)**2/(w**2).sum()/n; q=F[:,quiet].sum(1); s=F[:,on].sum(1); hi=np.percentile(s,95); p=s>hi*.25; pin=p&np.r_[False,p[:-1]]&np.r_[p[1:],False]; g=~(p|np.r_[False,p[:-1]]|np.r_[p[1:],False])
    T=np.arange(k)*n/FS; first=np.argmax(p); 
    # power of the envelope's parts: is the noise as strong in quiet moments of a packet as in loud ones?
    x=s[pin]; y=q[pin]; cc=np.corrcoef(x,y)[0,1]
    return db(np.median(q[pin])),db(np.median(q[g])),db(np.median(F[g][:,car].sum(1))),db(np.median(s[pin])),cc,db(np.median(F[g][:,on].sum(1)))
if __name__=='__main__':
    with Pool(6) as P: R=np.array(P.map(one,M))
    for n_,b in (('good',~bad),('poor',bad)): print(n_,'noise beside: in packets %.1f, in the pauses %.1f | in-band noise in the pauses %.1f | carrier in the pauses %.1f | packets %.1f dBFS | goes with the momentary power %.2f'%tuple(np.median(R[b],0)[[0,1,5,2,3,4]]))
    print('spread in the pauses: good %.2f poor %.2f'%(R[~bad,1].std(),R[bad,1].std())); print('carrier in the pauses, good:',np.round(np.sort(R[~bad,2]),1)[[0,8,16,24,-1]],'poor:',np.round(np.sort(R[bad,2]),1)[[0,4,8,12,-1]])
