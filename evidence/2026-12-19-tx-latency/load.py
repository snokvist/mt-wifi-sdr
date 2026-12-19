# mt-wifi-sdr evidence: old and new pace of the messages to the card in turns, every core busy at nice 19, NOTHING ON AIR (SDR mode up without SDR_TX). sudo python3 -I load.py
import fcntl, importlib.util, os, re, struct, subprocess, sys, time
if open('/sys/module/mt7921e/parameters/sdr_tx').read().strip()!='N': sys.exit('SDR_TX=1')
open('/sys/kernel/debug/mt7921_sdr/tx_dry','w').write('Y'); assert open('/sys/kernel/debug/mt7921_sdr/tx_dry').read().strip()=='Y'
m=importlib.util.spec_from_file_location('t',os.path.dirname(os.path.abspath(__file__))+'/../../tools/sdr_tx.py'); T=importlib.util.module_from_spec(m); m.loader.exec_module(T)
I='/sys/kernel/tracing/instances/sdrtx'; os.makedirs(I,exist_ok=True); w=lambda f,v: open(f'{I}/{f}','w').write(v)
P=[]
try:
    w('buffer_size_kb','16384'); w('trace_clock','mono'); w('events/sched/sched_switch/filter','prev_comm == "sdr_tx" || next_comm == "sdr_tx"'); w('events/sched/sched_switch/enable','1')
    good=T.quiet_cpus(); P=[subprocess.Popen([sys.executable,'-I','-c','while 1: pass'],preexec_fn=lambda: os.nice(19)) for _ in range(os.cpu_count())]; time.sleep(1); os.sched_setaffinity(0,good); p=bytes(40000)
    PACE='/sys/kernel/debug/mt7921_sdr/dplay_pace'; N={125:[],150:[]}
    for rep in range(6):
        for pc in ((125,150) if rep%2 else (150,125)):
            prio,ahead,cpus=(40,4096,good) if rep%3 else (0,262144,good); name=f'pace {pc}, {"real-time writer, limit 4096" if prio else "normal writer, no limit"}'; open(PACE,'w').write(str(pc))
            os.sched_setaffinity(0,cpus); os.sched_setscheduler(0,os.SCHED_FIFO if prio else os.SCHED_OTHER,os.sched_param(prio)); w('trace',''); w('tracing_on','1')
            fd=os.open('/dev/mt7921_sdr',os.O_RDWR); fcntl.ioctl(fd,T.TUNE,struct.pack('<Q',5805000000)); fcntl.ioctl(fd,0x4004530c,struct.pack('<I',ahead)); fcntl.ioctl(fd,T.TX_START,struct.pack('<I',5000000)); t=time.time()
            try:
                while time.time()<t+20: os.write(fd,p)
            except BrokenPipeError: pass
            dur=time.time()-t; w('tracing_on','0'); a=bytearray(24); fcntl.ioctl(fd,T.TX_STOP,a,True); os.close(fd); os.sched_setscheduler(0,os.SCHED_OTHER,os.sched_param(0)); r=struct.unpack(T.RES,a); N[pc].append(r[1])
            out=None; G=[]; run=0; on=None
            for l in open(f'{I}/trace'):
                x=re.search(r'\[(\d+)\].*? (\d+\.\d+): sched_switch: prev_comm=(.*?) prev_pid=\d+ prev_prio=(-?\d+) prev_state=(\S+) ==> next_comm=(.*?) next_pid=\d+ next_prio=(-?\d+)',l)
                if not x: continue
                c,ts,pc,pp,ps,nc,np_=x.groups(); ts=float(ts)
                if pc=='sdr_tx':
                    if on: run+=ts-on
                    out=(ts,ps,nc,np_,c); on=None
                if nc=='sdr_tx':
                    if out: G.append((ts-out[0],out[1],out[2],out[3],out[4],c,out[0]))
                    on=ts
            G.sort(reverse=True); print(f'{name}: {dur:.1f} s, end {r[1]}, ring low {r[4]}, feeder on a CPU {run/max(dur,.1)*100:.0f} %; longest times off (ms, state when it left, who then, its prio, cpu -> cpu):',[(round(g[0]*1e3,2),)+g[1:6] for g in G[:4]],flush=True)
    print('AB',N,'PROVEN' if N[150]==[1]*6 and N[125].count(4)>=4 else 'NOT PROVEN',flush=True)
finally:
    open('/sys/kernel/debug/mt7921_sdr/dplay_pace','w').write('150')
    for q in P: q.kill()
    for q in P: q.wait()
    w('events/sched/sched_switch/enable','0'); w('tracing_on','0'); os.rmdir(I)
