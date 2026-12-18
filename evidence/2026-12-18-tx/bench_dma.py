# mt-wifi-sdr evidence (FINDINGS "TX"): cycles per access, quiet and while the PDA writes 4 KB blocks to TARGET; tone off
import os
D = '/sys/kernel/debug/mt7921_sdr/bench'
def run(addr, op, dma, iters=30000):
    f = os.open(D, os.O_WRONLY)
    try: os.write(f, f'{addr:x} {op} {iters} 0ffe0c00 {dma:x}'.encode())
    finally: os.close(f)
    return int(open(D).read()) / iters / 16
T = (0, 0x02044000, 0x02054000, 0x00930000)
print(f'{"PDA target:":34s}' + ''.join(f'{"none" if not t else f"{t:08x}":>10s}' for t in T))
for name, addr, op in (('DC store', 0x8308fc08, 0), ('DC store + 20 ALU', 0x8308fc08, 9), ('DC store + data RAM load', 0x8308fc08, 5),
                       ('data RAM store + 20 ALU', 0x02043140, 9), ('data RAM load 02043140', 0x02043140, 1),
                       ('data RAM load 02044000', 0x02044000, 1), ('data RAM load 02054000', 0x02054000, 1),
                       ('ILM load 00930000', 0x00930000, 1), ('SYSRAM load', 0x00403c00, 1)):
    print(f'{name:34s}' + ''.join(f'{run(addr, op, t):10.2f}' for t in T), flush=True)
