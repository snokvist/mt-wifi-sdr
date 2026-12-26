# TESTLAT again, from the raw words: places never measured (count 0) are left out
import json,re,subprocess,os,sys,math
from collections import defaultdict,Counter
B=os.path.expanduser('~/.cache/mt-tx/'); SC='SCRATCH/'
def fisher(a,b,c,d):
    n=a+b+c+d; r=a+b; k=a+c; p=lambda x: math.comb(k,x)*math.comb(n-k,r-x)/math.comb(n,r); p0=p(a); return sum(p(x) for x in range(max(0,r+k-n),min(r,k)+1) if p(x)<=p0*1.0000001)
for S in ('lat-1','lat-2','lat-3'):
    O=B+S; M=json.load(open(O+'/far/many.json'))
    L=[(int(m[1]),[int(x,16) for x in m[2].split()]) for m in re.finditer(r'TESTLAT (\d): ([0-9a-f ]+)',open(O+'/far/kernel.txt').read())]
    o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]
    assert len(M)==len(L)==len(N),(len(M),len(L),len(N))
    bad=[n>-16 for n in N]; pat=[]
    for c,v in L:
        lat=[(x&0xffff)/(x>>16) if x>>16 else None for x in v]; pat.append(' '.join('  -  ' if q is None else f'{q:5.2f}' for q in lat))
    print('==',S,'poor',sum(bad),'of',len(bad)); print(' latency patterns (cycle 0..7):')
    G=defaultdict(list)
    for p,b in zip(pat,bad): G[p].append(b)
    for p,b in sorted(G.items(),key=lambda x:-len(x[1]))[:10]: print('  ',p,' starts',len(b),'poor',sum(b))
    print(' counts:',Counter(tuple(x>>16 for x in v) for _,v in L).most_common(6))
    if sum(bad):
        for name,key in (('chosen cycle mod 8',lambda i:L[i][0]),('chosen cycle mod 4',lambda i:L[i][0]%4),('fuller half of the two (cycle 3 against 7)',lambda i:(L[i][1][3]>>16)>(L[i][1][7]>>16)),('chosen cycle, turned by that half',lambda i:(L[i][0]+4*((L[i][1][3]>>16)>(L[i][1][7]>>16)))%8),('chosen cycle and sum of cycle 3',lambda i:(L[i][0]%2,L[i][1][3]&0xffff))):
            T=defaultdict(list)
            for i,b in enumerate(bad): T[key(i)].append(b)
            print(' ',name,{k:f'{sum(v)}/{len(v)}' for k,v in sorted(T.items())})
            if len(T)==2: (a,b_)=T.values(); print('     Fisher p = %.3f'%fisher(sum(a),len(a)-sum(a),sum(b_),len(b_)-sum(b_)))
        print('  order:',''.join('X' if b else '.' for b in bad))
