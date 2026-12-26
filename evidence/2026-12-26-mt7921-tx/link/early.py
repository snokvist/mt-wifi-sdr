# the Radxa's lost packets around the start: when, how long, at which shift, and when its streams (re)started
import json,os,re,sys
for r in sys.argv[1:]:
    o=os.path.expanduser(f'~/.cache/mt-tx/{r}'); J=json.load(open(o+'/run.json')); F=json.load(open(o+'/far/sent.json')); a=J['alone']; T0=J['t00']; U=78.125/128
    pc=lambda u:u+J['k0']+(J['k1']-J['k0'])*(u-J['a2'])/(J['b2']-J['a2'])
    got={}; bad=[]
    for l in open(o+'/chip.log'):
        s,_,j=l.partition(' ')
        if j.startswith('{"ev":"rx.frame"'):
            e=json.loads(j)
            if e['crc']: bad.append((float(s)-T0,e['len'],e['rate'],round(e['cfo']*U))); continue
            k=int.from_bytes(bytes.fromhex(e['body'])[:4],'little'); got.setdefault(k,(float(s),e['cfo']*U,max(e['evm'])if 0 else e['evm'][0]))
    S=[(pc(t)-T0,k,f) for t,k,f,_ in F['sent']]; print('==',r,'alone from/to, both from:',[round(x-T0,2) for x in a])
    L=[(round(t,2),k%5,round(f)) for t,k,f in S if k not in got and -9<t<3.5]; 
    kinds={0:'100q',1:'1500',3:'1500',2:'100',4:'100'}
    print('  lost (s:kind@shift):',' '.join(f'{t}:{kinds[k]}@{f}' for t,k,f in L))
    ch=[(round(t,2),round(f,1)) for (t,k,f),(t0,k0,f0) in zip(S[1:],S) if abs(f-f0)>1 and t<8]; print('  shift changes:',ch)
    gaps=[(round(t0,2),round(1e3*(t-t0))) for (t,_,_),(t0,_,_) in zip(S[1:],S) if t-t0>.025 and t<8]; print('  sending gaps (from, ms):',gaps)
    sd=sorted((g[0]-T0,g[1],g[2]) for k,g in got.items()); last=None
    for t,c,e in sd:
        if t<4 and (last is None or t-last>=.25): print(f'  {t:.2f}s cfo {c:+.0f} evm {e}',end=' |'); last=t
    print('\n  damaged:',[(round(t,2),n,c) for t,n,_,c in bad if t<3][:40])
