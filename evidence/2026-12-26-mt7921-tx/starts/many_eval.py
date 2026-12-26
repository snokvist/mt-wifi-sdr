import json,os,sys,numpy as np
from multiprocessing import Pool
O=sys.argv[1]; M=json.load(open(O+'/far/many.json')); FS=20e6; db=lambda x:10*np.log10(np.maximum(x,1e-20))
R=[]
for l in open(O+'/chip.log'):
    i=l.find('{"ev":"rx.frame"')
    if i<0: continue
    e=json.loads(l[i:]); b=bytes.fromhex(e['body'])[:4]; R.append((e['tsfl'],int.from_bytes(b,'little') if e['crc']==0 else -1,e['evm'][0],e['snr'][0],e['snr'][1],e['rssi'][0],e['rssi'][1],e['crc']==0,e['rate'],e['len'],e['cfo']*.61))
R=np.array(R,float); t=np.unwrap(R[:,0],period=2**32)/1e6
# a new start: more than 40 ms without a packet
cut=np.r_[0,np.nonzero(np.diff(t)>.04)[0]+1,len(R)]; chip=[]
for a,b in zip(cut[:-1],cut[1:]):
    if b-a<20: continue
    q=R[a:b]; g=q[(q[:,8]==9)&(q[:,9]>1000)]; chip.append((t[a],b-a,np.median(q[:,2]),np.median(q[:,3]),np.median(q[:,4]),np.median(q[:,5]),np.median(q[:,6]),int(g[:,7].sum()),len(g),int(q[:,7].sum()),np.median(q[:,10])))
def raw(m):
    z=np.load(f"{O}/far/m-{m['g']}-{m['s']}.npy"); n=1<<14; w=np.hanning(n); k=len(z)//n; F=(abs(np.fft.fft(z[:k*n].reshape(k,n)*w,axis=1))**2).mean(0)/(w**2).sum()/n; f=np.fft.fftfreq(n,1/FS)-5e6-50e3
    p=lambda a,b: float(db(F[(f>=a)&(f<b)].sum())); on=p(-2.2e6,2.2e6); return on,p(-3e3,3e3)-on,p(-8.8e6,-3.5e6)-on,p(3.5e6,8e6)-on
if __name__=='__main__':
    print(len(M),'starts sent,',len(chip),'found by the chip')
    with Pool(6) as P: W=P.map(raw,M)
    np.save(O+'/W.npy',W); json.dump([[float(v) for v in c] for c in chip],open(O+'/chip.json','w'))
    ok=len(M)==len(chip)
    for k,m in enumerate(M):
        c=chip[k] if ok else None; print(m['g'],m['s'],('evm %.0f snr %.0f/%.0f rssi %.0f/%.0f long %d/%d good %d/%d cfo %+.0f'%(c[2],c[3],c[4],c[5],c[6],c[7],c[8],c[9],c[1],c[10])) if ok else '','| raw: level %.1f, centre %.1f, below %.1f, above %.1f'%W[k])
