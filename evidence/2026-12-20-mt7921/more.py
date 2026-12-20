import fcntl, os, struct, sys, time, numpy as np
START, STOP, INFO, GAIN, TUNE, CHAIN = 0x40085301, 0x5302, 0x80385303, 0x40105304, 0x40085305, 0x40045306
fd=os.open('/dev/mt7921_sdr',os.O_RDONLY); D='/sys/kernel/debug/mt7921_sdr/'
def dbg(f,*a):
    with open(D+f,'w') as h: h.write(' '.join(f'{x:x}' for x in a))
    return int(open(D+f).read().split()[1],16)
def tune(hz): fcntl.ioctl(fd,TUNE,struct.pack('<Q',hz))
def start(r,m): fcntl.ioctl(fd,START,struct.pack('<II',r,m))
def stop():
    fcntl.ioctl(fd,STOP)
    while os.read(fd,4<<20): pass
def info(): return struct.unpack('<QQQ7I4x',fcntl.ioctl(fd,INFO,bytes(56)))
def gain(*g): fcntl.ioctl(fd,GAIN,struct.pack('<IIIi',*g))
try:
    # 1. VCO calibration against the vendor's result on every scanned channel
    scan=sys.argv[1]+'/adie/';                     # the folder scan.tar.xz is unpacked in
    fs=sorted(int(n[:-2]) for n in os.listdir(scan) if n.endswith('.a')); worst=[]
    for f in fs:
        v={r:int(x,16) for b,r,x in (l.split() for l in open(f'{scan}{f}.a') if l.strip()) if b=='1'}
        tune(f*10**6); d=dbg('rf',0,0xd74); worst.append((abs((d>>16)-(int(v['d74'])>>16)),f,d,v['d74'],dbg('rf',0,0xd78)&7,v['d78']&7,dbg('rf',0,0xdac)&0x3fffffff==v['dac']&0x3fffffff or hex(dbg('rf',0,0xdac))))
    worst.sort(reverse=True); print('calibration result, card against vendor, largest differences of [31:16]:')
    for w in worst[:6]: print('  diff %d at %d MHz: %08x vendor %08x, latch %d vendor %d, word as vendor: %s'%w)
    print('  latch differs on',[w[1] for w in worst if w[4]!=w[5]])
    # 2. edges and a fine step
    for hz in (2390000000,2500000000,5150000000,5850000000,2437000100): tune(hz); print('tuned',hz,f"{dbg('rf',0,0xca8):08x}")
    for hz in (2389000000,5900000000,6130000000):
        try: tune(hz); print('NOT refused',hz)
        except OSError as e: print('refused',hz,e.strerror)
    # 3. gain steps on a quiet channel: noise level, both chains
    def level(c,g):
        fcntl.ioctl(fd,CHAIN,struct.pack('<I',c)); gain(*g); start(40,5500); n=0; b=b''
        while n<(8<<20): b=os.read(fd,4<<20); n+=len(b)
        stop(); w=np.frombuffer(b[:1<<20],'<u4'); i=(((w>>16)&0x3fff)^0x2000).astype(float)-0x2000; q=((w&0x3fff)^0x2000).astype(float)-0x2000
        return 10*np.log10(np.median(i*i+q*q)+1e-9)
    for c in (0,1):
        print(f'chain {c}: LNA 0..4 (LPF 8, dig 20)',*(f'{level(c,(1,l,8,20)):.1f}' for l in range(5)),'| LPF 0..9 (LNA 4, dig 20)',*(f'{level(c,(1,4,p,20)):.1f}' for p in range(10)),'| dig 0 8 16 24 (LNA 4, LPF 8)',*(f'{level(c,(1,4,8,g)):.1f}' for g in (0,8,16,24)),flush=True)
    # 4. transmit must be refused
    for n,c,a in (('TX_START',0x4004530a,struct.pack('<I',1000000)),('TX',0xc0305307,bytes(48))):
        try: fcntl.ioctl(fd,c,a); print(n,'NOT refused')
        except OSError as e: print(n,'refused:',e.strerror)
    print('debugfs:',sorted(os.listdir(D)))
    # 5. 60 s without a gap
    fcntl.ioctl(fd,CHAIN,struct.pack('<I',0)); gain(0,0,0,0)
    for r,m in ((40,2437),(80,5210)):
        start(r,m); n=0; t0=time.monotonic(); c0=os.times()
        while time.monotonic()-t0<60: n+=len(os.read(fd,4<<20))
        dt=time.monotonic()-t0; c1=os.times(); stop(); p,by,dr,sg,dg,bl,*_=info()
        print(f'60 s at {r} MS/s, {m} MHz: {n/dt/1e6:.1f} MB/s, drops {dr}, seq {sg}, device {dg}, bad {bl}, reader CPU {100*(c1[0]+c1[1]-c0[0]-c0[1])/dt:.0f} %',flush=True)
    # 6. the rate word both chains leave behind
    fcntl.ioctl(fd,CHAIN,struct.pack('<I',2)); start(40,5210); os.read(fd,4<<20); stop(); print('both chains at 40: 830ad448',f"{dbg('phy',0x830ad448,0,0):08x}", '440',f"{dbg('phy',0x830ad440,0,0):08x}")
    fcntl.ioctl(fd,CHAIN,struct.pack('<I',0)); print('CSD 124:',f"{dbg('phy',0x83000124,0,0):08x}")
finally: os.close(fd)
# 7. runs of zero words in the captures, after all timing
for n in sorted(os.listdir('cap')):
    if n.endswith('.bin') and not n.startswith('c2') and n.split('_')[2][:4] in ('2412','5180','5210','5200'):
        z=np.concatenate(([0],(np.fromfile('cap/'+n,'<u4')==0).view(np.int8),[0])); d=np.diff(z); L=np.flatnonzero(d==-1)-np.flatnonzero(d==1); print(n,'longest zero run',L.max() if len(L) else 0,'runs>=16:',int((L>=16).sum()))
