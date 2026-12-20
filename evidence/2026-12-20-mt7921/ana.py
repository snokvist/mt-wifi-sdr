"""Per capture: floor, zero words, repeated samples, the strongest bursts' spectrum centre and L-STF carrier offset."""
import sys, os, re, numpy as np
from multiprocessing import Pool
def iq(w): return (((((w>>16)&0x3fff)^0x2000).astype(np.int32)-0x2000)+1j*(((w&0x3fff)^0x2000).astype(np.int32)-0x2000)).astype(np.complex64)
def one(p):
    c,r,f=re.match(r'c(\d)_(\d+)_(\d+)',os.path.basename(p)).groups(); c=int(c); fs=int(r)*1e6; f=int(f)
    w=np.fromfile(p,'<u4',count=12_000_000); o=[]
    for k,ww in ([(0,w[0::2]),(1,w[1::2])] if c==2 else [(c,w)]):
        z=np.count_nonzero(ww==0); rep=np.mean(ww[1:]==ww[:-1]); e=np.mean(ww[1::2][:len(ww)//2]==ww[0::2][:len(ww)//2])
        x=iq(ww); n=int(fs*4e-6); m=len(x)//n; pw=(np.abs(x[:m*n].reshape(m,n))**2).mean(1); fl=np.percentile(pw,10)
        q=x[:m*n].reshape(m,n)[pw<np.percentile(pw,30)][:4000]; N=64; s=np.fft.fftshift((np.abs(np.fft.fft(q[:,:N*(n//N)].reshape(-1,N)*np.hanning(N)))**2).mean(0))
        shape=10*np.log10(s[[4,10,20,44,54,60]]/np.median(s))
        on=pw>30*fl; st=np.flatnonzero(np.diff(on.astype(np.int8))==1)+1; en=np.flatnonzero(np.diff(on.astype(np.int8))==-1)+1
        if len(en) and len(st) and en[0]<=st[0]: en=en[1:]
        L=min(len(st),len(en)); b=sorted(((pw[s0+1:e0].mean() if e0-s0>1 else 0),s0,e0) for s0,e0 in zip(st[:L],en[:L]) if e0-s0>=6)[::-1][:12]; t=[]
        for P,s0,e0 in b:
            seg=x[s0*n+n:e0*n-n]; seg=seg[:len(seg)//256*256].reshape(-1,256)
            if not len(seg): continue
            S=np.fft.fftshift((np.abs(np.fft.fft(seg*np.hanning(256)))**2).mean(0)); S=np.convolve(S,np.ones(5)/5,'same'); h=np.flatnonzero(S>S.max()/20)
            ctr=((h[0]+h[-1])/2-128)*fs/256/1e6; bw=(h[-1]-h[0])*fs/256/1e6
            d=int(round(.8e-6*fs)); best=(0,0)
            for a in range(max(0,s0*n-n),s0*n+n,d//4):
                y=x[a:a+6*d]; v=np.vdot(y[:-d],y[d:]); g=abs(v)/(np.vdot(y,y).real*5/6+1e-9)
                if g>best[0]: best=(g,np.angle(v)/(2*np.pi*.8e-6)/1e3)
            t.append(f'{10*np.log10(P/fl):.0f}dB@{ctr:+.1f}/{bw:.0f}'+(f' cfo{best[1]:+.0f}k' if best[0]>.85 else ''))
        o.append(f'{os.path.basename(p)[:-4]:16s} ch{k} floor {10*np.log10(fl):5.1f} peak {np.abs(x).max():5.0f} zero {z} rep {rep*100:.1f}% pair {e*100:.1f}% noise '+' '.join(f'{v:+.0f}' for v in shape)+f' bursts {L}: '+', '.join(t[:5]))
    return '\n'.join(o)
if __name__=='__main__':
    d=sys.argv[1]; fl=sorted(os.path.join(d,n) for n in os.listdir(d) if n.endswith('.bin'))
    with Pool(3) as p:
        for s in p.imap(one,fl): print(s,flush=True)
