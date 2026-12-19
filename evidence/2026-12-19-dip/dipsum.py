import json,glob,os,sys
D=[json.load(open(f)) for f in glob.glob(os.path.expanduser(sys.argv[1]+'/*.json'))]
for n in ('old','new'):
    v=[d for d in D if d['name']==n]; w=lambda d,i:d['dip'][i][2]<-5
    if not v: continue
    print(f'{n}: {len(v)} starts; narrow at 160 MS/s, chain 0: {sum(not w(d,0) for d in v)}, chain 1: {sum(not w(d,1) for d in v)}; step and width disagree: {sum((d["step"][c]==4)==w(d,c) for d in v for c in (0,1))}; changed by the wear: {sum(d["step"]!=d["step after"] or (d["dip after"][2]<-5)!=w(d,0) for d in v)}')
    print(f'     level fault chain 0: {sum(abs(d["level"][0])>3 for d in v)}, chain 1: {sum(abs(d["level"][1])>3 for d in v)} {[d["level"] for d in v if max(map(abs,d["level"]))>3]}; starts with zero runs: {sum(any(map(sum,d["runs"].values())) for d in v)} {[sum(map(sum,d["runs"].values())) for d in v if any(map(sum,d["runs"].values()))]}')
