#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Summarise an adie_scan.sh directory: which A-die registers move on their own, which set the band,
which change per channel, and how this die's 2.4 GHz state compares with driver/sdr_stock_2g.h.
usage: adie_tables.py SCANDIR [--stock driver/sdr_stock_2g.h]
Bank b in the dump is bridge port 1 - b (docs/rf.md: port 1 = firmware bank 0)."""
import argparse
import re
from pathlib import Path


def load(p):
    d = {}
    for line in Path(p).read_text().split('\n'):
        if line:
            b, r, v = line.split()
            d[(1 - int(b), int(r, 16))] = int(v, 16)     # key: (bridge port, register)
    return d


def band(mhz):
    return '2g' if mhz < 3000 else '5g' if mhz < 5925 else '6g'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('scan')
    ap.add_argument('--stock', default=str(Path(__file__).parent.parent / 'driver/sdr_stock_2g.h'))
    a = ap.parse_args()
    d = Path(a.scan)
    mhz = sorted(int(p.stem) for p in d.glob('*.a') if (d / f'{p.stem}.b').exists())
    A = {f: load(d / f'{f}.a') for f in mhz}
    B = {f: load(d / f'{f}.b') for f in mhz}
    keys = sorted(A[mhz[0]])
    moving = {k for f in mhz for k in keys if A[f][k] != B[f][k]}
    print(f'{len(mhz)} channels: ' + ', '.join(f'{b} {sum(band(f) == b for f in mhz)}' for b in ('2g', '5g', '6g')))
    print(f'moving on their own (a != b on some channel): {len(moving)}: '
          + ' '.join(f'{p}/{r:03x}' for p, r in sorted(moving)))
    steady = [k for k in keys if k not in moving]

    by = {b: [f for f in mhz if band(f) == b] for b in ('2g', '5g', '6g')}
    for b, fs in by.items():
        if not fs:
            continue
        const = [k for k in steady if len({A[f][k] for f in fs}) == 1]
        perch = [k for k in steady if len({A[f][k] for f in fs}) > 1]
        print(f'\n[{b}] {len(fs)} channels {fs[0]}..{fs[-1]}: {len(const)} constant, {len(perch)} per channel')
        if b != '2g' and by['2g']:
            ref = by['2g'][len(by['2g']) // 2]
            diff = [k for k in const if A[fs[0]][k] != A[ref][k]]
            print(f'  constant over {b} and different from {ref}: {len(diff)}')
        print('  per channel: ' + ' '.join(f'{p}/{r:03x}' for p, r in perch))
        for k in ((1, 0x184), (0, 0x184), (1, 0x160), (0, 0x160), (1, 0xc68), (0, 0xc68), (1, 0xc04), (0, 0xc04)):
            print(f'  {k[0]}/{k[1]:03x}: ' + ' '.join(f'{A[f][k]:08x}' for f in fs[:6]) + (' ...' if len(fs) > 6 else ''))

    # This die against the author's 2.4 GHz table (band state at 2437, per-channel 1..13)
    src = Path(a.stock).read_text()
    band_tab = [(int(p), int(r, 16), int(v, 16)) for p, r, v in
                re.findall(r'\{ (\d), (0x[0-9a-f]+), (0x[0-9a-f]+) \}', src)]
    if 2437 in A:
        same = sum(A[2437][(p, r)] == v for p, r, v in band_tab)
        mv = sum((p, r) in moving for p, r, v in band_tab)
        print(f'\nauthor band table vs this die at 2437: {same} of {len(band_tab)} equal ({mv} of the entries move on their own)')
        diffs = [(p, r, v, A[2437][(p, r)]) for p, r, v in band_tab if A[2437][(p, r)] != v and (p, r) not in moving]
        for p, r, v, ours in diffs[:40]:
            print(f'  {p}/{r:03x}: author {v:08x}  ours {ours:08x}')
        if len(diffs) > 40:
            print(f'  ... {len(diffs) - 40} more')


if __name__ == '__main__':
    main()
