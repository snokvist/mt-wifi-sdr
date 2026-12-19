# mt-wifi-sdr evidence: which bits of the digital gain must change for it to be taken over?   python3 -I rule.py DIR     (DIR: raw.tar.xz, unpacked)
import json,sys,glob,collections
S=sys.argv[1]; AUTO=(16,10); LIVE=(0b001011,0b110100)      # bits that always take effect, chain 0 / 1
b=lambda x:format(x&63,'06b'); left=[]
print('per faulty start: missed of n where the last change flips one of the always-bits | where it flips none (changes of 3 dB or more)')
for f in sorted(glob.glob(S+'/r1/s5.json')+glob.glob(S+'/r2/s*.json')+glob.glob(S+'/r3/s*.json')):
    r=json.load(open(f)); n=[[0,0,0,0],[0,0,0,0]]
    if r.get('prone',0)<2 : continue
    for t in r['T']:
        w=t[0]; o,v,g=(t[4],t[5],t[6]) if '/r3/' in f else (t[2],t[3],t[4])
        if o is None or (o!='auto' and max(o)>90): continue
        via={'present':None,'old way':None,'by 31':31,'gain 31, gain':31,'fixed':31,'fixed, live':31,'by 24':24}.get(w,'skip')
        if via=='skip': continue
        for c in (0,1):
            a=AUTO[c] if o=='auto' else round(o[c]); p=a if via is None else via
            if abs(p-v)<3: continue
            miss=abs(g[c]-v)>1.6; k=0 if (p^v)&63&LIVE[c] else 2; n[c][k]+=1; n[c][k+1]+=miss
            if miss and (k==0 or via==24): left.append((f[-10:-5],w,'ch%d'%c,'old',a,'via',via,'want',v,'got',g[c],'flips',b(p^v)))
    print(f'  {f[-10:-5]}:  ch0 {n[0][1]}/{n[0][0]} | {n[0][3]}/{n[0][2]}    ch1 {n[1][1]}/{n[1][0]} | {n[1][3]}/{n[1][2]}')
print('misses the rule does not explain, and all by way of 24:',len(left)); [print('  ',*x) for x in left[:70]]
