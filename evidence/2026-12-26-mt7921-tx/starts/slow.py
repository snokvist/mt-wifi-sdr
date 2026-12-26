# slow.py DIR: noise in the gaps between the signal's copies (R = 5.333/DIV MHz apart) against the signal, per start, by tx_arm
import json,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); FS=20e6; n=2048; w=np.hanning(n); f=(np.fft.fftfreq(n,1/FS)-5.05e6+10e6)%20e6-10e6; 
def one(m):
    DIV=m.get('div',1); R=16e6/3/DIV; gap=(abs((f/R)%1-.5)*R<.25e6/DIV)&(f>-4.5e6)&(f<9.4e6); on=(abs(f)<2.2e6/DIV)&(abs(f)>.3e6/DIV)
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); k=len(z)//n; F=abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2; q=F[:,gap].mean(1); s=F[:,on].mean(1); p=s>np.percentile(s,99)*.25          # (95 found silence where packets fill less than 5 %)
    p&=np.r_[False,p[:-1]]&np.r_[p[1:],False]; return float(10*np.log10(np.median(q[p])/s[p].mean()))
if __name__=='__main__':
    with Pool(6) as P: N=P.map(one,M)
    prone=False
    for d in sorted({m.get('div',1) for m in M}):
        G={}
        for m,x in zip(M,N):
            if m.get('div',1)==d: G.setdefault(str('jklmoqst'.find(m['mode'])) if m['mode']!='n' else 'default',[]).append(x)
        v=[x for y in G.values() for x in y]; prone|=d==1 and max(v)>-16; print(f'  {24*d} cycles:',' | '.join(f'{a}: '+' '.join(f'{x:.0f}' for x in y) for a,y in G.items()),f'| spread {max(v)-min(v):.1f} dB')
    sys.exit(0 if prone else 3)
