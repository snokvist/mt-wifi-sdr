import gzip,json,sys,statistics as st
from collections import Counter
G={}; C=Counter()
for l in gzip.open(sys.argv[1],'rt',errors='replace'):
    i=l.find('{"ev":"rx.'); 
    if i<0: continue
    try: e=json.loads(l[i:])
    except ValueError: C['cut']+=1; continue
    C[e['ev']]+=1; b=e.get('body',''); k=b.find('4741494e')
    if k<0 or 'rssi' not in e: continue
    p=int(b[k+8:k+10],16); p-=256*(p>127); G.setdefault(p,[]).append((*e['rssi'],*e['snr'],e['evm'][0]))
print(dict(C))
for p,v in sorted(G.items()): print(p,'dBm set:',len(v),'packets at the Radxa, rssi',[st.median(x[i] for x in v) for i in (0,1)],'snr',[st.median(x[i] for x in v) for i in (2,3)],'evm',st.median(x[4] for x in v))
