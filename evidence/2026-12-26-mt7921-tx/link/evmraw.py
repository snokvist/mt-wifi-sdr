# error of the recorded packets against what was sent, by carrier and symbol.  evmraw.py DIR
import numpy as np,glob,sys,os; L=os.path.expanduser('~/.cache/mt-tx/modem/link/'); sys.path.insert(0,L); import wifi_np as W,mix7
FS=20e6; C=np.array([k for k in range(-26,27) if k]); PI=np.isin(C,(-21,-7,7,21)); db=lambda x:10*np.log10(x+1e-20); REF={}
def ref(s,k):
    m,n=mix7.KIND[k%9]
    if (s,k) not in REF: REF[s,k]=W.frame(mix7.body(s,k),k,1+k%127,mcs=m)
    return REF[s,k]
def five(z):
    n=len(z); n-=n%4; Z=np.fft.fft(z[:n]*np.exp(-2j*np.pi*5e6*np.arange(n)/FS)); q=n//4; return np.fft.ifft(np.r_[Z[:q//2],Z[-(q-q//2):]])/4
for p in sorted(glob.glob(sys.argv[1]+'/far/raw-*-[12].npy')):
    s=int(os.path.basename(p).split('-')[1]); x=five(np.load(p)); lt=ref(s,0)[160:320]; X=np.fft.fft(x,1<<20); cand=[]
    e=np.convolve(abs(x)**2,np.ones(100)/100,'same'); on=e>5*np.percentile(e,30); d=np.diff(np.r_[0,on,0].astype(int)); st=[a for a,b in zip(np.flatnonzero(d>0),np.flatnonzero(d<0)) if b-a>600]; res=[]
    for a in st:
        best=None; seg=x[max(0,a-150):a+700]
        for f in np.arange(40e3,110e3,2e3):          # 52 kHz shift + the card's own
            c=abs(np.correlate(seg*np.exp(-2j*np.pi*f/5e6*np.arange(len(seg))),lt,'valid')); i=int(c.argmax())
            if best is None or c[i]>best[0]: best=(c[i],f,i)
        o=max(0,a-150)+best[2]-160; f=best[1]
        if o<0: continue
        # which packet: the known signs of its data; try all of the nearby ones by length and first symbols
        dcv=x[max(0,o-300):o-60].mean() if o>400 else 0
        y0=x[o:]; got=None
        for k in range(250):
            r=ref(s,k)
            if len(r)>len(y0): continue
            y=y0[320:720]*np.exp(-2j*np.pi*f/5e6*np.arange(320,720)); 
            if len(r)<720: q=len(r)-320
            else: q=400
            c=sum(abs(np.vdot(r[320+j:320+j+80],y[j:j+80])) for j in range(0,q-79,80))/np.sqrt((abs(r[320:320+q])**2).sum()*(abs(y[:q])**2).sum())
            if got is None or c>got[0]: got=(c,k)
        if got[0]<.8: continue
        k=got[1]; r=ref(s,k); y=y0[:len(r)]; t=np.arange(len(r))
        for _ in range(3): w=y*np.exp(-2j*np.pi*f/5e6*t)*np.conj(r); h=np.array([w[j:j+160].sum() for j in range(0,len(w)-159,160)]); f+=np.polyfit(np.arange(len(h))*160,np.unwrap(np.angle(h)),1)[0]*5e6/2/np.pi
        def err(y):
            y=y*np.exp(-2j*np.pi*f/5e6*t); S=lambda v:np.fft.fft(np.stack([v[320+80*n+8:][:64] for n in range((len(r)-320)//80)]),axis=1)[:,C]; A,B=S(y),S(r); H=(A*np.conj(B)).sum(0)/(abs(B)**2).sum(0); 
            for _ in range(2): ph=np.angle((A*np.conj(H*B)).sum(1)); A=A*np.exp(-1j*ph)[:,None]; H=(A*np.conj(B)).sum(0)/(abs(B)**2).sum(0)
            E=A/H-B; return (abs(E)**2).mean(0)/(abs(B)**2).mean(),(abs(E)**2).mean()/(abs(B)**2).mean()
        ca,al=err(y); cb,bl=err(y-dcv*np.exp(0j)); res.append((k,f,al,bl,ca,cb))
    if not res: print(os.path.basename(p),'no packet matched',len(st)); continue
    a=np.array([r[2] for r in res]); b=np.array([r[3] for r in res]); ca=np.mean([r[4] for r in res],0); cb=np.mean([r[5] for r in res],0); g=lambda v:' '.join(f'{db(v[(abs(C)>=lo)&(abs(C)<=hi)].mean()):.0f}' for lo,hi in ((1,2),(3,6),(7,13),(14,20),(21,26)))
    print(f'{os.path.basename(p)}: {len(res)}/{len(st)} packets, offset {np.median([r[1] for r in res])/1e3:.1f} kHz; error {db(np.median(a)):.1f} dB, by distance from the carrier (1-2,3-6,7-13,14-20,21-26): {g(ca)} | without the carrier taken from the pause before: {db(np.median(b)):.1f} dB: {g(cb)}',flush=True)
