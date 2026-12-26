import json,re,subprocess,sys
from collections import defaultdict
O=sys.argv[1]; SC='SCRATCH/'; M=json.load(open(O+'/far/many.json')); L=[[int(x,16) for x in m[1].split()] for m in re.finditer(r'TESTLAT \d: ([0-9a-f ]+)',open(O+'/far/kernel.txt').read())][-len(M):]
o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]; assert len(N)==len(M)==len(L)
A=all((v[0]>>16)==0==(v[4]>>16) for v in L) and all(round((v[c]&0xffff)/(v[c]>>16))==q for v in L for c,q in ((1,37),(2,36),(3,36)))
G=defaultdict(list)
for m,n in zip(M,N): G[m['g'],m['mode']].append(n)
for name,ms in (('bus held','abcdefgi'),('bus raised each time','01234567')):
    k=[(q,v) for q,v in G.items() if q[1] in ms]; mixed=sum(0<sum(x>-16 for x in v)<len(v) for _,v in k)
    print(f'{name}: poor {sum(x>-16 for _,v in k for x in v)} of {sum(len(v) for _,v in k)}; groups mixed inside {mixed} of {len(k)} |',' '.join(f"{ms.index(q[1])}:{''.join('X' if x>-16 else '.' for x in v)}" for q,v in sorted(k,key=lambda z:(ms.index(z[0][1]),z[0][0]))))
bad=sum(x>-16 for x in N); print(f'pattern says {"clean" if A else "prone"}; poor {bad} of {len(N)}'); sys.exit(0 if bad>=8 else 3)
