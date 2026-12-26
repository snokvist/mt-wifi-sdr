import json,re,subprocess,sys
from collections import defaultdict
O=sys.argv[1]; SC='SCRATCH/'; M=json.load(open(O+'/far/many.json')); L=[[int(x,16) for x in m[1].split()] for m in re.finditer(r'TESTLAT \d: ([0-9a-f ]+)',open(O+'/far/kernel.txt').read())][-len(M):]
o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]; assert len(N)==len(M)==len(L)
A=all((v[0]>>16)==0==(v[4]>>16) for v in L) and all(round((v[c]&0xffff)/(v[c]>>16))==q for v in L for c,q in ((1,37),(2,36),(3,36)))
G=defaultdict(list)
for m,n in zip(M,N): G[m['mode']].append(n)
for lv,ms in (('as it was, random','r'),('level 1: GO','ABCDEFGH'),('level 2: + enables, load pulse','IJKLMNOP'),('level 3: + clock forces','QRSTUVWX')):
    v=[x for m in ms for x in G.get(m,[])]; mixed=sum(0<sum(x>-16 for x in G.get(m,[]))<len(G.get(m,[])) for m in ms); print(f'{lv}: poor {sum(x>-16 for x in v)} of {len(v)}, groups mixed inside {mixed} of {len(ms)} |',' '.join(''.join('X' if x>-16 else '.' for x in G.get(m,[])) for m in ms),'| dB',' '.join(f'{sum(G[m])/len(G[m]):.1f}' for m in ms if m in G))
bad=sum(x>-16 for x in N); r=[x for x in G['r']]; print(f'pattern says {"clean" if A else "prone"}; random starts poor {sum(x>-16 for x in r)} of {len(r)}, all {bad} of {len(N)}'); sys.exit(0 if bad>=6 else 3)
