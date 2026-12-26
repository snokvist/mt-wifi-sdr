# PR build: starts by tx_arm (j k l m o q s t = 0 to 7) and with the default (n)
import json,re,subprocess,sys
O=sys.argv[1]; SC='SCRATCH/'; M=json.load(open(O+'/far/many.json')); o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]; assert len(N)==len(M)
G={}
for m,n in zip(M,N): G.setdefault(m['mode'],[]).append(n)
s=lambda v:''.join('X' if x>-16 else '.' for x in v)
print('  tx_arm',' '.join(f'{i}:{s(G[c])}' for i,c in enumerate('jklmoqst') if c in G),'| default',s(G.get('n',[])),f"| dB good {min(N):.1f} to {max([x for x in N if x<=-16] or [0]):.1f}")
sys.exit(0 if any(x>-16 for x in N) else 3)
