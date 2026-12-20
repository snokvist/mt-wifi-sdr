# mt-wifi-sdr evidence: the response of the TX filter from two spectra, as found and with the test pattern, and what better taps could do.   python3 eval.py (in this folder)
import json, numpy as np, design as d
s=json.load(open('spectra.json')); base=10**(np.array(s['base']['db'])/10); A=s['as found']; B=s['test pattern']
f=(A['f0']+np.arange(len(A['db']))*A['df'])/1e6; a=10**(np.array(A['db'])/10); b=10**(np.array(B['db'])/10)
pk=lambda p,x:p[abs(f-x)<.06].max(); dB=lambda x:10*np.log10(x); fs=4.999694
T=f[np.argmax(np.where(abs(f-5806)<.1,a,0))]; ks=[-5,-4,-3,-2,-1,1]; off=np.array([1.]+[1+k*fs for k in ks]+[1+2*fs]); pos=np.array([T]+[T+k*fs for k in ks]+[T+2*fs-40])
chg=np.array([dB(pk(b,x)/pk(a,x)) for x in pos]); comb=[128]+[0]*7+[256]
def err(F,mask=None):
    m=dB(np.maximum(abs(d.H(comb,off/F)),1e-3)**2); g=np.where(m>-20,1,0); o=np.sum((chg-m)*g)/g.sum(); return np.sqrt(np.sum(((chg-m-o)*g)**2)/g.sum()),o,m+o
Fs=np.arange(15,500,1.); e=[err(F)[0] for F in Fs]; i=np.argsort(e)[:1]; print('best clock MHz',Fs[i],'rms',np.round(np.array(e)[i],2),'| within 1.5 dB:',Fs[np.array(e)<1.5])
for F in (Fs[i[0]],240.): r=err(F); print(F,'offset',round(float(r[1]),1),[(round(float(5805+o),1),round(float(c),1),round(float(m),1)) for o,c,m in zip(off,chg,r[2])],'(MHz, measured, model)')
pa,pb=np.clip(a-base,0,None),np.clip(b-base,0,None); near=lambda x,r=.08:abs(f-x)<r
print('copies, dB to the tone, before -> after:',[(round(5805+float(o),1),round(float(dB(pk(a,x)/pk(a,T))),1),round(float(dB(pk(b,x)/pk(b,T))),1)) for o,x in zip(off[1:],pos[1:])])
cp=np.any([near(x) for x in pos[1:]],0); skip=near(T)|near(T-1)|near(T-2); inch=abs(f-5805)<2.5
for n,m in (('copies in view',cp),('lines between, whole view',~cp&~skip),('all outside our 5 MHz',~inch),('unwanted inside our 5 MHz',inch&~skip)): print(n,[round(float(dB(p[m].sum()/p[near(T)].sum())),1) for p in (pa,pb)])
F=float(Fs[i[0]]); ident=[0]*8+[512]
for W in (.5,1,2,2.5): q=d.design(F,W); print(f'{2*W} MHz wide: as found {d.copies(ident,F,W):.1f}, test pattern {d.copies(comb,F,W):.1f}, best {d.copies(q,F,W):.1f} {list(map(int,q))}')
