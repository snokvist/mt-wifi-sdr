import json,re,subprocess,sys
O=sys.argv[1]; SC='SCRATCH/'; M=json.load(open(O+'/far/many.json')); L=[[int(x,16) for x in m[1].split()] for m in re.finditer(r'TESTLAT \d: ([0-9a-f ]+)',open(O+'/far/kernel.txt').read())][-len(M):]
o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]
P={' '.join(f'{(x&0xffff)/(x>>16):.1f}' if x>>16 else '-' for x in v) for v in L}; low=min((x&0xffff)/(x>>16) for v in L for x in v if x>>16); bad=sum(n>-16 for n in N); g=sorted(n for n in N if n<=-16)
print(f'poor {bad} of {len(N)} | patterns {sorted(P)} | predicted {"prone" if low<35.5 else "clean"} | {"prone" if bad else "no poor start"} | good starts {g[0] if g else 0:.1f} to {g[-1] if g else 0:.1f} dB')
