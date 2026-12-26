# noise beside the packets against time; only while a packet is on air
import json,os,sys,numpy as np
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); FS=20e6; n=1024; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; quiet=((abs(f-2.75e6)<.15e6)|(abs(f+2.75e6)<.15e6)|((f>5.0e6)&(f<9.6e6))); on=(abs(f)<2.2e6)&(abs(f)>.3e6); db=lambda x:10*np.log10(np.maximum(x,1e-12))
for m in M[:int(sys.argv[2])]:
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; F=abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2/(w**2).sum()/n; q=F[:,quiet].sum(1); s=F[:,on].sum(1); T=np.arange(k)*n/FS*1e3
    hi=np.percentile(s,95); p=s>hi*.25; p&=np.r_[False,p[:-1]]&np.r_[p[1:],False]; r=q[p]/np.median(s[p]); t=T[p]; best=(0,0)
    for P in np.arange(1.5,16.0,.002):
        c=abs((r-r.mean())@np.exp(-2j*np.pi*t/P))/len(r)/r.std()
        if c>best[0]: best=(c,P)
    L=''.join('.' if not (x:=r[(t>=a)&(t<a+.384)]).size else ('X' if db(np.median(x))>-19 else ('x' if db(np.median(x))>-22 else '-')) for a in np.arange(0,T[-1],.384))
    print(m['g'],m['s'],'on air %.0f %%; noise 10/50/90 %%: %.1f %.1f %.1f; period %.3f ms = %.2f blocks, %.2f'%(100*p.mean(),*db(np.percentile(r,[10,50,90])),best[1],best[0]*0+best[1]/.768,best[0]),L[:150])
