# the receiver's quality figures by stream and second: bytime.py chip.log
import json,sys,numpy as np
R=[]
for l in open(sys.argv[1]):
    i=l.find('{"ev":"rx.frame"')
    if i>=0: e=json.loads(l[i:]); R.append((e['tsfl']/1e6,e['snr'][0],e['snr'][1],e['evm'][0],e['rssi'][0],e['rssi'][1],e['crc']==0,e['rate'],e['len'],e['cfo']*.61))
R=np.array(R); cut=np.flatnonzero(np.diff(R[:,0])>1)+1
for j,p in enumerate(np.split(R,cut)):
    t=p[:,0]-p[0,0]; big=(p[:,7]==9)&(p[:,8]>1000); print(f'stream {j}: {len(p)} frames; per second (evm, snr a/b, rssi a/b, long 16-QAM 3/4 good):',' | '.join(f'{np.median(q[:,3]):.0f} {np.median(q[:,1]):.0f}/{np.median(q[:,2]):.0f} {np.median(q[:,4]):.0f}/{np.median(q[:,5]):.0f} {int(q[b,6].sum())}/{int(b.sum())}' for q,b in ((p[(t>=k)&(t<k+1)],big[(t>=k)&(t<k+1)]) for k in range(int(t[-1])+1)) if len(q)))
