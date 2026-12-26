import json,re,subprocess,sys
O=sys.argv[1]; SC='SCRATCH/'; M=json.load(open(O+'/far/many.json')); K=open(O+'/far/kernel.txt').read(); off=[]; air=[]; dry=None
for l in K.splitlines():
    if 'tx stream started' in l: dry=', dry' in l
    m=re.search(r'TESTLAT \d: ([0-9a-f ]+)',l)
    if m: v=[int(x,16) for x in m[1].split()]; (off if dry else air).append(' '.join(f'{round((x&0xffff)/(x>>16),1):g}' if x>>16 else '-' for x in v[:4])+'/'+' '.join(f'{round((x&0xffff)/(x>>16),1):g}' if x>>16 else '-' for x in v[4:]))
o=subprocess.run(['python3','-I',SC+'modes.py',O],capture_output=True,text=True).stdout; N=[float(x) for l in o.splitlines() if l.startswith('group') for x in re.findall(r'-\d+\.\d',l)]
clean=all(x=='- 37 36 36/- 37 36 36' for x in air); print(f'off {sorted(set(off))} | on air {sorted(set(air))} | rule on air: {"clean" if clean else "prone"} | poor {sum(n>-16 for n in N)} of {len(N)}')
