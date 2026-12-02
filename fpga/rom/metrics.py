#!/usr/bin/env python3
"""布局布线质量指标：占用范围、走线跳数、绕行率与最高频率。

- 跳数：ROUTING 中源线与目标线不在同一格的 pip 个数（跨格一次算一跳）。
- HPWL：一条线网所有端点（驱动单元与负载单元）所在格的外接框半周长，是这条线网至少要跨的格数。
- 绕行率：Σ跳数 / ΣHPWL，越接近 1 越说明走线都在相邻格之间直接连接。
全局时钟网（$glbnet）走专用时钟树，不计入。
"""
import json, re, sys, os
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))   # ../owner.py 两个实例共用
from owner import owners

rx_bel = re.compile(r'X(\d+)/Y(\d+)/')
rx_w = re.compile(r'X(\d+)/Y(\d+)/(.*)')
DESIGN = ('u_input', 'u_sched', 'u_src', 'u_fifo', 'u_out')




def measure(routed, report):
    d = json.load(open(routed))
    top = d['modules']['top']
    cells, nets = top['cells'], top['netnames']
    own = owners(cells)
    blk = lambda n: own[n] or 'other'
    loc = {}
    for n, c in cells.items():
        m = rx_bel.match(c['attributes'].get('NEXTPNR_BEL', ''))
        if m:
            loc[n] = (int(m.group(1)), int(m.group(2)))
    bit_cells = {}
    for n, c in cells.items():
        for port, bits in c['connections'].items():
            for b in bits:
                if isinstance(b, int):
                    bit_cells.setdefault(b, set()).add(n)

    def box(pred):
        ps = [loc[n] for n, c in cells.items() if n in loc and c['type'] in ('TRELLIS_COMB', 'TRELLIS_FF', 'DP16KD') and pred(n)]
        if not ps:
            return None
        x0, y0 = min(p[0] for p in ps), min(p[1] for p in ps)
        x1, y1 = max(p[0] for p in ps), max(p[1] for p in ps)
        return [x0, y0, x1, y1, (x1 - x0 + 1) * (y1 - y0 + 1), len(set(ps))]

    boxes = {b: box(lambda n, b=b: blk(n) == b) for b in DESIGN + ('u_front',)}
    design_box = box(lambda n: blk(n) in DESIGN)
    all_box = box(lambda n: blk(n) != 'other' or True)

    hops = hpwl = 0
    worst = []
    for name, x in nets.items():
        if name.startswith('$glbnet'):
            continue
        r = x.get('attributes', {}).get('ROUTING')
        if not r:
            continue
        ends = set()
        for b in x.get('bits', []):
            for cn in bit_cells.get(b, ()):
                if cn in loc:
                    ends.add(loc[cn])
        if len(ends) < 2:
            continue
        h = (max(e[0] for e in ends) - min(e[0] for e in ends)) + (max(e[1] for e in ends) - min(e[1] for e in ends))
        parts = r.split(';')
        n_h = 0
        for i in range(0, len(parts) - 2, 3):
            w, p = parts[i], parts[i + 1]
            if not p:
                continue
            mw, mp = rx_w.match(w), rx_w.match(p)
            ms = re.match(r'(-?\d+)_(-?\d+)_', mp.group(3).split('->')[0])
            if not ms:
                continue
            sx, sy = int(mp.group(1)) + int(ms.group(1)), int(mp.group(2)) + int(ms.group(2))
            if (sx, sy) != (int(mw.group(1)), int(mw.group(2))):
                n_h += 1
        hops += n_h
        hpwl += h
        worst.append((n_h - h, name, n_h, h))
    worst.sort(reverse=True)
    rep = json.load(open(report))
    fmax = {('ext_clk' if 'ext_clk' in k else 'clk50'): round(v['achieved'], 2) for k, v in rep['fmax'].items()}
    return {
        'design_box': design_box, 'all_box': all_box, 'blocks': boxes,
        'hops': hops, 'hpwl': hpwl, 'detour': round(hops / hpwl, 3) if hpwl else None,
        'fmax': fmax, 'worst_nets': [w[1:] for w in worst[:5]],
    }


if __name__ == '__main__':
    base = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), 'build')
    print(json.dumps(measure(os.path.join(base, 'routed.json'), os.path.join(base, 'report.json')), ensure_ascii=False, indent=1))
