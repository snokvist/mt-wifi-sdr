"""Both A-die banks in SDR mode (debugfs rf) against the vendor firmware's scan at a channel: regdiff.py SCAN.a [SCAN.b]"""
import sys, json
D='/sys/kernel/debug/mt7921_sdr/rf'
def rd(p,r):
    with open(D,'w') as f: f.write(f'{p:x} {r:x}')
    return int(open(D).read().split()[1],16)
def load(p): return {(1-int(b),int(r,16)):int(v,16) for b,r,v in (l.split() for l in open(p) if l.strip())}
a=load(sys.argv[1]); b=load(sys.argv[2]) if len(sys.argv)>2 else a
now={k:rd(*k) for k in a}
d=[k for k in sorted(a) if now[k]!=a[k] and a[k]==b[k]]
print(len(a),'read,',len(d),'differ (not counting what moves by itself)')
for k in d: print(f'{k[0]}/{k[1]:03x} vendor {a[k]:08x} sdr {now[k]:08x}')
print('TOP 02c',f'{rd(5,0x2c):08x}','b00',f'{rd(5,0xb00):08x}')
