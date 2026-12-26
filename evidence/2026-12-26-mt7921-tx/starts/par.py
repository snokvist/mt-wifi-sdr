# parity model: a store at cycle x lands on bus edge floor(1.25 x + phi); state = parity(edge(arm)) ^ parity(edge(samples)) ^ const. Which samples' cycle s fits ALL sessions, whatever phi each has?
import json,re,subprocess,os,sys
from math import floor
SC='SCRATCH/'; B=os.path.expanduser('~/.cache/mt-tx/'); D={}
for S in sys.argv[1:]:
    O=B+S; M=json.load(open(O+'/far/many.json')); o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]
    off=2 if S.startswith('arm') else 0; G={}          # test build: stamp i+1, one before the store: cycle i+2
    for m,n in zip(M,N):
        i='jklmoqst'.find(m['mode']); a=(i+off)%8 if i>=0 else 1 if m['mode']=='n' and S.startswith('fin') else None
        if S.startswith('fin') and m['mode']=='n': a=int(os.environ.get('DEF_'+S.replace('-','_'),'3' if S in ('fin-1','fin-2','fin-3') else '1'))
        if a is not None: G.setdefault(a,[]).append(n)
    D[S]=G; print(S,' '.join(f"{a}:{sum(x>-16 for x in v)}/{len(v)}" for a,v in sorted(G.items())),'| odd ones out:',[(a,x) for a,v in sorted(G.items()) for x in v if (x>-16)!=(sum(y>-16 for y in v)>len(v)/2)])
p=lambda x,f: floor(1.25*x+f)%2
R=[]
for s in range(8):
    for c in (0,1):
        w=[]
        for S,G in D.items(): w.append(min((sum((p(a,f)^p(s,f)^c)!=(x>-16) for a,v in G.items() for x in v),f) for f in [i/8+.01 for i in range(8)]))
        R.append((sum(x for x,_ in w),s,c,[f'{x} wrong, phi {f:.2f}' for x,f in w]))
for r in sorted(R)[:6]: print(f'samples at cycle {r[1]}, same edge is {"poor" if r[2] else "clean"}: {r[0]} wrong in all:',r[3])
