import json,re,subprocess,os
from collections import Counter,defaultdict
B=os.path.expanduser('~/.cache/mt-tx/'); SC='SCRATCH/'
for S in [f'lat-{k}' for k in (1,2,3)]+[f'pat-{k}' for k in range(1,9)]:
    O=B+S; M=json.load(open(O+'/far/many.json')); L=[(int(m[1]),[int(x,16) for x in m[2].split()]) for m in re.finditer(r'TESTLAT (\d): ([0-9a-f ]+)',open(O+'/far/kernel.txt').read())][-len(M):]
    o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]; assert len(N)==len(L)==len(M)
    G=defaultdict(list); C=defaultdict(list)
    for (c,v),n in zip(L,N): G[tuple(x>>16 for x in v)].append(n>-16); C[c].append(n>-16)
    print(S,'poor',sum(n>-16 for n in N),'of',len(N),'| counts by cycle 0..7: poor/starts:','; '.join(f'{k}: {sum(b)}/{len(b)}' for k,b in sorted(G.items(),key=lambda x:-len(x[1]))[:6]))
    if sum(n>-16 for n in N): print('      by chosen cycle:',{k:f'{sum(b)}/{len(b)}' for k,b in sorted(C.items())})
