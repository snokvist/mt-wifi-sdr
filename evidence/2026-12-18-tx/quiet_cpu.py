# mt-wifi-sdr evidence (FINDINGS "TX"): the CPU whose core took the fewest device interrupts in the last 0.3 s, for the sample
# feeder. Interrupt work goes before any thread, real-time ones too: on the CPU that served the USB 3 receiver the feeder's
# sleep woke up to 2.3 ms late. Prints "QUIET BUSIEST". usage: quiet_cpu.py
import os, time
def irqs():
    rows = [l.split() for l in open('/proc/interrupts')]; cpus = [int(c[3:]) for c in rows[0]]
    return {c: sum(int(r[1 + k]) for r in rows[1:] if r[0][:-1].isdigit()) for k, c in enumerate(cpus)}
a = irqs(); time.sleep(0.3); b = irqs(); d = {c: b[c] - a[c] for c in b if c in a}
core = {c: open(f'/sys/devices/system/cpu/cpu{c}/topology/core_id').read() for c in d}
load = {c: sum(d[x] for x in d if core[x] == core[c]) for c in d}; ok = os.sched_getaffinity(0)
print(min((c for c in d if c in ok), key=lambda c: (load[c], d[c], -c)), max(d, key=d.get))
