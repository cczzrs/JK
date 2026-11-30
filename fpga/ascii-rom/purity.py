#!/usr/bin/env python3
"""检查每个 PFU 格（PLC2，4 个切片）里是不是只有一个部分的单元。"""
import json, re, sys, collections
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))   # ../owner.py 两个实例共用
from owner import owners
def check(routed):
    cells = json.load(open(routed))['modules']['top']['cells']
    own = owners(cells)
    tiles = collections.defaultdict(set)
    for n, c in cells.items():
        if c['type'] not in ('TRELLIS_COMB', 'TRELLIS_FF'):
            continue
        m = re.match(r'X(\d+)/Y(\d+)/SLICE', c['attributes'].get('NEXTPNR_BEL', ''))
        if not m:
            continue
        p = own[n]
        tiles[(int(m.group(1)), int(m.group(2)))].add(p)
    mixed = {k: sorted(v) for k, v in tiles.items() if len(v) > 1}
    return len(tiles), mixed
if __name__ == '__main__':
    n, mixed = check(sys.argv[1])
    print('PFU 格', n, '混放', len(mixed), list(mixed.items())[:8])
