# filter values for the 17-tap symmetric FIR (h0..h8, h8 = centre, 512 = 1): sum of all taps 512 (the DC null stays right), |H| <= 1 everywhere
import numpy as np
from scipy.optimize import linprog
g=np.arange(0,1,1/2000)/2                       # frequency / filter clock
B=lambda x: np.stack([2*np.cos(2*np.pi*np.atleast_1d(x)*j) for j in range(8,0,-1)]+[np.ones(len(np.atleast_1d(x)))],1)
H=lambda q,x: B(x)@(np.asarray(q)/512)
sinc=lambda x:np.sinc(x)
def copies(q,F,W,fs=5.0):                       # power of all copies against the signal, flat +-W MHz before the hold
    f=np.linspace(-W,W,81); p0=(sinc(f/fs)*H(q,f/F))**2; return 10*np.log10(sum(((sinc((f+k*fs)/fs)*H(q,(f+k*fs)/F))**2) for k in range(-12,13) if k).mean()/p0.mean())
def design(F,W,fs=5.0,droop=0.7):               # least worst copy, with H >= droop inside the signal
    f=np.linspace(0,W,21); fk=np.unique(np.round(np.abs(np.concatenate([np.linspace(-W,W,21)+k*fs for k in range(-6,7) if k])),4)); wt=np.abs(sinc(fk/fs))
    n=9; c=np.r_[np.zeros(n),1]; A=[];b=[]
    M=B(fk/F)*wt[:,None]
    A+= [np.c_[M,-np.ones(len(fk))],np.c_[-M,-np.ones(len(fk))]]; b+=[np.zeros(len(fk))]*2
    G=B(g); A+=[np.c_[G,np.zeros(len(g))],np.c_[-G,np.zeros(len(g))]]; b+=[np.where(g<0.02,1,0.99)]*2
    P=B(f/F); A+=[np.c_[-P,np.zeros(len(f))]]; b+=[-droop*np.ones(len(f))]
    r=linprog(c,A_ub=np.vstack(A),b_ub=np.concatenate(b),A_eq=np.r_[[2.]*8,1,0][None],b_eq=[1],bounds=[(-1,1)]*9+[(0,None)])
    if r.status: return None
    q=np.round(r.x[:9]*512).astype(int); q[8]+=512-(2*q[:8].sum()+q[8]); return q
import sys
if __name__=='__main__' and len(sys.argv)==3:          # CLOCK W: the taps, as JSON
    import json; q=design(float(sys.argv[1]),float(sys.argv[2])); assert q is not None and abs(H(q,g)).max()<1.006 and 2*q[:8].sum()+q[8]==512
    print(json.dumps(list(map(int,q))))
elif __name__=='__main__':
    ident=[0]*8+[512]; comb=[128]+[0]*7+[256]
    print('test pattern', comb, 'max |H|', abs(H(comb,g)).max())
    for F in (20,40,80,160,320): print(f'clock {F}: test pattern, dB at 5806 -> 1 MHz, and copies:',{f'{5805+x}':round(float(20*np.log10(abs(H(comb,abs(x)/F))[0]+1e-4)),1) for x in (1,-4,6,-9,-14,-19,-24)})
    for W in (0.5,1.0,2.0):
        print(f'signal {2*W} MHz wide: copies without filter {copies(ident,80,W):.1f} dB;',{F:(None if (q:=design(F,W)) is None else (round(float(copies(q,F,W)),1),round(float(abs(H(q,g)).max()),2),list(map(int,q)))) for F in (20,40,80,160,320)})
