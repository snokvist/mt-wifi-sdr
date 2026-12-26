import json,re,subprocess,sys,random
from collections import defaultdict
O=sys.argv[1]; SC='SCRATCH/'; M=json.load(open(O+'/far/many.json'))
o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]; assert len(N)==len(M)
R=[]; one=[]; end=[]; seen=None                      # per stream on air: its own start stamps and the end stamps before it
for l in open(O+'/far/kernel.txt'):
    if m:=re.search(r'STAMP (one|list|end) (\w+) (\w+) (\d+)',l): (end if m[1]=='end' else one).append((m[1],m[2],m[3],int(m[4])))
    elif 'tx stream started' in l:
        if ', dry' not in l: R.append((prev if seen else [],one))
        seen=', dry' not in l; one=[]; end=[]
    elif 'TESTLAT' in l: prev=end; one=[]
R=R[-len(M):]; assert len(R)==len(M),(len(R),len(M))
st=[(n>-16)^(m['mode']=='e') for m,n in zip(M,N)]; bad=sum(n>-16 for n in N); print(f'poor {bad} of {len(N)}; stamps per start {sorted({len(b) for _,b in R})}, per end {sorted({len(a) for a,_ in R})}')
if not bad: sys.exit(3)
C=defaultdict(dict)
for k,(a,b) in enumerate(R):
    cnt=defaultdict(int)
    for kind,ad,v,s in a+b: cnt[kind,ad,v]+=1; C[kind,ad,v,cnt[kind,ad,v]][k]=s
def wrong(d,q,S): 
    G=defaultdict(list)
    for k,s in d.items(): G[s%q].append(S[k])
    return sum(min(sum(v),len(v)-sum(v)) for v in G.values()),G
random.seed(1); L=[]
for key,d in C.items():
    if len(d)<len(M)*.6: continue
    w,G=wrong(d,8,st); T=[]
    for _ in range(300): S=st[:]; random.shuffle(S); T.append(wrong(d,8,S)[0])
    L.append((w/len(d),w,len(d),sorted(T)[3],key,' '.join(f'{c}:{sum(G[c])}/{len(G[c])}' for c in range(8) if c in G),wrong(d,16,st)[0]))
for f,w,n,lo,key,g,w16 in sorted(L)[:int(sys.argv[2]) if len(sys.argv)>2 else 45]: print(f'{w:3d} of {n} wrong (chance, lowest 1 %: {lo}), mod 16: {w16} |',*key,'|',g)
