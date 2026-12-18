# mt-wifi-sdr evidence (FINDINGS "TX"): does a smaller PCIe read request size on the card make the PDA transfers gentler on
# the DC store? tone off. Restores the setting at the end.
import os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); DEV = '02:00.0'
D = '/sys/kernel/debug/mt7921_sdr/'
def pci(v=None):
    r = subprocess.run(['setpci', '-s', DEV, 'CAP_EXP+8.w' + (f'={v:04x}' if v is not None else '')], capture_output=True, text=True, check=True)
    return int(r.stdout, 16) if v is None else None
def wr(name, text):
    f = os.open(D + name, os.O_WRONLY)
    try: os.write(f, text.encode())
    finally: os.close(f)
def bench(dma):
    wr('bench', f'8308fc08 0 30000 0ffe0c00 {dma:x}'); return int(open(D + 'bench').read()) / 480000
old = pci(); print(f'DevCtl {old:04x}: read request {128 << (old >> 12 & 7)} B, payload {128 << (old >> 5 & 7)} B', flush=True)
try:
    for k in range(old >> 12 & 7, -1, -1):
        pci(old & 0x8fff | k << 12)
        assert pci() >> 12 & 7 == k
        wr('pda', '2048000 10000 1 50 4000')
        l = [x for x in subprocess.run(['dmesg'], capture_output=True, text=True).stdout.splitlines() if 'sdr: pda 50 x' in x][-1]
        us = int(re.search(r'chunks: (\d+) us', l).group(1))
        print(f'\nread request {128 << k} B: PDA {50 * 65536 / us:.0f} MB/s, DC store {bench(0):.2f} cycles quiet, {bench(0x02044000):.2f} during transfers', flush=True)
        subprocess.run([sys.executable, '-I', HERE + '/dplay_dry.py', '0.5', '2', '3', '4', '5'], check=True)
finally:
    pci(old); print(f'restored DevCtl {pci():04x}')
