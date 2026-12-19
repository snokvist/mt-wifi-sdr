# mt-wifi-sdr evidence (FINDINGS "Transmit stream"), transmitter off:   sudo python3 -I shortbursts.py TOOLS_DIR
# 300 single bursts of random length, transmitter off: the feeder's look at the A-die against the program's own switch-off
import os, random, sys, importlib.util
s=importlib.util.spec_from_file_location('t',sys.argv[1]+'/sdr_tx.py'); T=importlib.util.module_from_spec(s); s.loader.exec_module(T)
assert open('/sys/module/mt7921e/parameters/sdr_tx').read().strip()=='N'
open('/sys/kernel/debug/mt7921_sdr/tx_dry','w').write('Y'); os.sched_setaffinity(0,T.quiet_cpus()); rnd=random.Random(4); bad=[]
for k in range(300):
    n=rnd.randint(1,120000); r=T.burst(bytes(4*n),5e6)
    if r['errno'] or r['end']!=1 or r['played']!=n: bad.append((n,r))
open('/sys/kernel/debug/mt7921_sdr/tx_dry','w').write('N'); print('300 short bursts,',len(bad),'bad',bad[:3]); sys.exit(bool(bad))
