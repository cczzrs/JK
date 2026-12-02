#!/usr/bin/env python3
"""从 yosys 与 nextpnr-ecp5 的结果提取真实的器件网格、单元位置、走线与时序，写成 build/layout.json。

用法：python3 extract.py（先运行 build.sh）。由 fpga/pinyin/extract.py 改写：读侧时钟是外部引脚 ext_clk，模块名与表数据换成 rom.jkm.json 的。
坐标都是 nextpnr 的 X/Y（等于 Trellis 的 C/R）；走线按 ROUTING 属性逐段还原：
每个被驱动的线在 pip 名中写成“dx_dy_线名”，源线所在格 = pip 所在格 + (dx, dy)。
"""
import json, re, os, collections
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))   # ../owner.py 两个实例共用
from owner import owners

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')
TRELLIS = os.path.join(os.path.dirname(os.path.dirname(os.popen('command -v nextpnr-ecp5').read().strip() or '/Users/cong/oss-cad-suite/bin/x')),
                       'share/trellis/database/ECP5/LFE5U-25F')

BLOCKS = [
    ('input', '输入触发', 'u_input'),
    ('sched', '流程调度', 'u_sched'),
    ('src', '源数据存储', 'u_src'),
    ('fifo', 'FIFO 队列', 'u_fifo'),
    ('out', '输出', 'u_out'),
    ('front', '前置调用', 'u_front'),
    ('clock', '时钟与引脚', None),
]
IDX = {b[0]: i for i, b in enumerate(BLOCKS)}
PREFIX = {b[2]: b[0] for b in BLOCKS if b[2]}
IO_BLOCK = {'clk': 'clock', 'button': 'front', 'led': 'front', 'clk_out': 'out', 'sdo': 'out', 'frame': 'out'}
rx_bel = re.compile(r'X(\d+)/Y(\d+)/(\w+?)(?:\.(\w+))?$')
rx_w = re.compile(r'X(\d+)/Y(\d+)/(.*)')


OWN = {}                          # 单元名 → u_xxx，main() 中由 owner.owners() 填入（进位链首尾单元按连线归属）


def block_of_cell(name, ctype):
    p = OWN.get(name) or name.split('.')[0]
    if p in PREFIX:
        return PREFIX[p]
    if ctype == 'TRELLIS_IO':
        return IO_BLOCK.get(name.split('$')[0].split('[')[0], 'clock')
    return 'clock'


def pfu_purity(placed):
    """每个 PFU 格（有切片单元的格）里有几个部分；mixed 为放了两个以上部分的格"""
    tiles = collections.defaultdict(set)
    for c in placed:
        if c[2] >= 0:
            tiles[(c[0], c[1])].add(c[5])
    owner = {'%d,%d' % k: next(iter(v)) for k, v in tiles.items() if len(v) == 1}
    return {'tiles': len(tiles), 'mixed': sum(1 for v in tiles.values() if len(v) > 1), 'owner': owner}


def pfu_detail(cells, nets_by_bit):
    """每个用到的 PFU 格（PLC2）：4 个切片 A—D，各 2 个组合单元（K0、K1）与 2 个触发器（FF0、FF1）。
    组合单元记 LUT 真值表（INITVAL）、用到的输入、模式（LOGIC 或 CCU2 进位）、是否接 F5（PFUMX）或 F6（L6MUX）多路器；
    触发器记时钟域、是否用使能 CE、复位 LSR、复位还是置位（REGSET）。"""
    tiles = {}

    def net_of(c, port):
        bits = c['connections'].get(port) or []
        return nets_by_bit.get(bits[0], '') if bits and isinstance(bits[0], int) else ''

    for n, c in cells.items():
        if c['type'] not in ('TRELLIS_COMB', 'TRELLIS_FF'):
            continue
        m = re.match(r'X(\d+)/Y(\d+)/SLICE([A-D])\.(\w+)', c['attributes'].get('NEXTPNR_BEL', ''))
        if not m:
            continue
        x, y, sl, sub = int(m.group(1)), int(m.group(2)), 'ABCD'.index(m.group(3)), m.group(4)
        blk = block_of_cell(n, c['type'])
        t = tiles.setdefault((x, y), {'x': x, 'y': y, 'blocks': set(), 'slices': [{'k': [None, None], 'ff': [None, None]} for _ in range(4)]})
        t['blocks'].add(IDX[blk])
        short = n.split('.', 1)[1] if '.' in n else n
        short = short if len(short) <= 48 else short[:45] + '…'
        if c['type'] == 'TRELLIS_COMB':
            idx = int(sub[-1])
            con = [p for p in ('A', 'B', 'C', 'D') if c['connections'].get(p)]
            p = c['parameters']
            mux = 'F6' if c['connections'].get('FXA') else ('F5' if c['connections'].get('OFX') else '')
            t['slices'][sl]['k'][idx] = {'n': short, 'b': IDX[blk], 'init': '%04X' % int(p.get('INITVAL', '0'), 2),
                                         'in': ''.join(con), 'mode': 'CCU2' if p.get('MODE') == 'CCU2' else 'LOGIC', 'mux': mux}
        else:
            idx = int(sub[-1])
            clk = net_of(c, 'CLK')
            p = c['parameters']
            t['slices'][sl]['ff'][idx] = {'n': short, 'b': IDX[blk], 'clk': 'ext_clk' if 'ext_clk' in clk else '50 MHz',
                                          'ce': bool(c['connections'].get('CE')), 'lsr': bool(c['connections'].get('LSR')),
                                          'set': p.get('REGSET', 'RESET'), 'd': 'M' if p.get('SD', '0').strip() == '0' else 'DI'}
    out = []
    for (x, y), t in sorted(tiles.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        t['blocks'] = sorted(t['blocks'])
        out.append(t)
    return out


def regions():
    """floorplan.py 中各部分的分区（X0, Y0, X1, Y1，含端点）"""
    src = open(os.path.join(HERE, 'floorplan.py'), encoding='utf-8').read()
    return {PREFIX[m[0]]: list(map(int, m[1:])) for m in
            re.findall(r'createRectangularRegion\("(\w+)", (\d+), (\d+), (\d+), (\d+)\)', src)}


def synth_stats():
    """读 yosys.log 中各模块的单元统计（综合结果，未经 nextpnr 打包）"""
    log = open(os.path.join(B, 'yosys.log'), encoding='utf-8').read()
    out = {}
    for mod, body in re.findall(r'=== (\S+) ===\n(.*?)(?===|\Z)', log, re.S):
        cnt = dict((t, int(n)) for n, t in re.findall(r'^\s+(\d+)\s+(LUT4|TRELLIS_FF|CCU2C|PFUMX|L6MUX21|DP16KD)\s*$', body, re.M))
        m = re.search(r'(input_trigger|sched|rom_src|afifo|out_tx|front_call)', mod)
        if cnt and m and mod != 'top':
            out[m.group(1)] = cnt
    return out


def main():
    d = json.load(open(os.path.join(B, 'routed.json')))
    top = d['modules']['top']
    cells, nets = top['cells'], top['netnames']
    OWN.update(owners(cells))
    rep = json.load(open(os.path.join(B, 'report.json')))

    # ---- 器件网格（Trellis tilegrid） ----
    g = json.load(open(os.path.join(TRELLIS, 'tilegrid.json')))
    prio = [('plc', ('PLC2',)), ('ebr', ('MIB_EBR', 'CIB_EBR', 'EBR')), ('dsp', ('MIB_DSP', 'MIB2_DSP', 'CIB_DSP', 'DSP')),
            ('pll', ('PLL',)), ('io', ('PIOT', 'PIOB', 'PICT', 'PICB', 'PICL', 'PICR', 'PIOL', 'PIOR', 'BANK', 'SYSIO')),
            ('clk', ('TAP', 'CENTER', 'ECLK', 'DCC', 'DCS', 'CMUX', 'SPICB'))]
    order = [p[0] for p in prio] + ['other']
    grid = {}
    for k, v in g.items():
        r, c = map(int, re.match(r'.*?R(\d+)C(\d+)', k).groups())
        cat = 'other'
        for name, keys in prio:
            if any(v['type'].startswith(x) for x in keys):
                cat = name
                break
        old = grid.get((c, r))
        if old is None or order.index(cat) < order.index(old):
            grid[(c, r)] = cat
    cols = max(c for c, r in grid) + 1
    rows = max(r for c, r in grid) + 1
    cats = order
    tiles = [[c, r, cats.index(t)] for (c, r), t in sorted(grid.items())]

    # ---- 封装焊球（CABGA256） ----
    iodb = json.load(open(os.path.join(TRELLIS, 'iodb.json')))
    pk = iodb['packages']['CABGA256']
    port_at = {}
    for n, c in cells.items():
        if c['type'] == 'TRELLIS_IO':
            port_at[c['attributes']['NEXTPNR_BEL']] = n.split('$')[0]
    balls = []
    for pin, info in sorted(pk.items()):
        bel = 'X%d/Y%d/PIO%s' % (info['col'], info['row'], info['pio'])
        balls.append([pin, info['col'], info['row'], info['pio'], port_at.get(bel, '')])

    # ---- 单元位置 ----
    placed = []
    per = {b[0]: collections.Counter() for b in BLOCKS}
    slices = {b[0]: set() for b in BLOCKS}
    pos = {b[0]: [] for b in BLOCKS}
    kind_of = {'TRELLIS_COMB': 'lut', 'TRELLIS_FF': 'ff', 'DP16KD': 'ebr', 'TRELLIS_IO': 'io', 'DCCA': 'dcc'}
    for n, c in cells.items():
        bel = c['attributes'].get('NEXTPNR_BEL')
        if not bel or c['type'] in ('VCC', 'GND'):
            continue
        m = rx_bel.match(bel)
        x, y, site, sub = int(m.group(1)), int(m.group(2)), m.group(3), m.group(4) or ''
        blk = block_of_cell(n, c['type'])
        kind = kind_of.get(c['type'], 'other')
        sl = 'ABCD'.index(site[-1]) if site.startswith('SLICE') else -1
        idx = int(sub[-1]) if sub and sub[-1].isdigit() else 0
        placed.append([x, y, sl, idx, kind, IDX[blk], n])
        per[blk][kind] += 1
        if sl >= 0:
            slices[blk].add((x, y, sl))
        pos[blk].append((x, y))

    # ---- 走线 ----
    bit_driver = {}
    for n, c in cells.items():
        for port, dirn in c.get('port_directions', {}).items():
            if dirn == 'output':
                for bit in c['connections'].get(port, []):
                    bit_driver[bit] = n
    segs, seen, wires_total = [], set(), 0
    net_count = collections.Counter()
    for name, x in nets.items():
        r = x.get('attributes', {}).get('ROUTING')
        if not r:
            continue
        if name.startswith('$glbnet'):
            blk = 'clock'
        else:
            drv = next((bit_driver[b] for b in x.get('bits', []) if b in bit_driver), None)
            blk = block_of_cell(drv, cells[drv]['type']) if drv else 'clock'
        net_count[blk] += 1
        parts = r.split(';')
        for i in range(0, len(parts) - 2, 3):
            w, p = parts[i], parts[i + 1]
            wires_total += 1
            if not p:
                continue
            mw, mp = rx_w.match(w), rx_w.match(p)
            src = mp.group(3).split('->')[0]
            ms = re.match(r'(-?\d+)_(-?\d+)_', src)
            if not ms:
                continue
            sx, sy = int(mp.group(1)) + int(ms.group(1)), int(mp.group(2)) + int(ms.group(2))
            tx, ty = int(mw.group(1)), int(mw.group(2))
            if (sx, sy) == (tx, ty):
                continue
            key = (min((sx, sy), (tx, ty)), max((sx, sy), (tx, ty)), IDX[blk])
            if key in seen:
                continue
            seen.add(key)
            segs.append([sx, sy, tx, ty, IDX[blk]])

    # ---- 金属走线层：从线名还原每根布线资源的整段位置 ----
    # 线名 [HV](00|01|02|06)[方向](轨道 2 位)(段号 2 位)：段号沿行进方向从 0 增加，起点 = 所在格 − 段号 × 方向，
    # 终点 = 起点 + 跨度 × 方向；驱动它的 pip 都在起点格（已用全部跨格线核对）。
    # 层按线型分：这是示意，Lattice 没有公开每种线在哪一层金属上。
    LAYERS = ['单元与局部连线', 'H00 相邻', 'V00 相邻', 'H01 跨 1', 'V01 跨 1', 'H02 跨 2', 'V02 跨 2', 'H06 跨 6', 'V06 跨 6', '全局时钟']
    rx_r = re.compile(r'([HV])(0[0126])([NSEWLRTB])(\d\d)(\d\d)$')
    STEP = {'E': (1, 0), 'W': (-1, 0), 'N': (0, -1), 'S': (0, 1), 'L': (-1, 0), 'R': (1, 0), 'T': (0, -1), 'B': (0, 1)}
    GLOBAL_KEYS = ('HPBX', 'VPTX', 'HPFE', 'HPRX', 'VPFS', 'LRPCLK', 'LLPCLK', 'URPCLK', 'ULPCLK', 'CLKO', 'G_', 'R_', 'L_', 'DCC', 'LDCC', 'JCLK')

    def wclass(base):
        m = rx_r.match(base)
        if m:
            o, sp = m.group(1), m.group(2)
            return 1 + ['00', '01', '02', '06'].index(sp) * 2 + (o == 'V'), m
        if any(k in base for k in GLOBAL_KEYS):
            return 9, None
        return 0, None

    wires, vias, wseen, vseen = [], [], set(), set()
    layer_count = collections.Counter()
    for name, x in nets.items():
        r = x.get('attributes', {}).get('ROUTING')
        if not r:
            continue
        if name.startswith('$glbnet'):
            bi = IDX['clock']
        else:
            drv = next((bit_driver[b] for b in x.get('bits', []) if b in bit_driver), None)
            bi = IDX[block_of_cell(drv, cells[drv]['type']) if drv else 'clock']
        parts = r.split(';')
        for i in range(0, len(parts) - 2, 3):
            w, p = parts[i], parts[i + 1]
            mw = rx_w.match(w)
            wx, wy, base = int(mw.group(1)), int(mw.group(2)), mw.group(3)
            lay, mr = wclass(base)
            if mr:
                o, sp, dr, tr, sg = mr.groups()
                sx, sy = STEP[dr]
                span = max(int(sp), 1)
                x0, y0 = wx - sx * int(sg), wy - sy * int(sg)
                x1, y1 = x0 + sx * span, y0 + sy * span
                key = (lay, tr, dr, x0, y0)
                if key not in wseen:
                    wseen.add(key)
                    wires.append([x0, y0, x1, y1, lay, int(tr), bi])
                    layer_count[LAYERS[lay]] += 1
            if not p:
                continue
            mp = rx_w.match(p)
            px, py = int(mp.group(1)), int(mp.group(2))
            src = mp.group(3).split('->')[0]
            ms = re.match(r'(-?\d+)_(-?\d+)_(.*)', src)
            if not ms:
                continue
            sxx, syy, sbase = px + int(ms.group(1)), py + int(ms.group(2)), ms.group(3)
            slay, smr = wclass(sbase)
            if lay == 9 and (sxx, syy) != (wx, wy):
                key = ('g', sxx, syy, wx, wy)
                if key not in wseen:
                    wseen.add(key)
                    wires.append([sxx, syy, wx, wy, 9, 0, bi])
                    layer_count[LAYERS[9]] += 1
            if slay != lay:
                lo, hi = min(slay, lay), max(slay, lay)
                vx, vy = (wx, wy) if lay == 0 else (sxx, syy) if slay == 0 else (px, py)
                tr = int((smr or mr).group(4)) if (smr or mr) else 0
                key = (vx, vy, lo, hi, tr)
                if key not in vseen:
                    vseen.add(key)
                    vias.append([vx, vy, lo, hi, bi, tr])

    syn = synth_stats()
    blocks = []
    for bid, name, mod in BLOCKS:
        modname = {'u_input': 'input_trigger', 'u_sched': 'sched', 'u_src': 'rom_src', 'u_fifo': 'jiang_pinyin_fifo',
                   'u_out': 'out_ext', 'u_front': 'front_call'}.get(mod)
        ps = pos[bid]
        cx = sum(p[0] for p in ps) / len(ps) if ps else 0
        cy = sum(p[1] for p in ps) / len(ps) if ps else 0
        blocks.append({
            'id': bid, 'name': name, 'instance': mod or '', 'module': modname or '',
            'synth': syn.get(modname, {}) if modname else {},
            'placed': {'comb': per[bid]['lut'], 'ff': per[bid]['ff'], 'ebr': per[bid]['ebr'],
                       'io': per[bid]['io'], 'dcc': per[bid]['dcc'], 'slices': len(slices[bid])},
            'nets': net_count[bid],
            'centroid': [round(cx, 2), round(cy, 2)],
            'bbox': [min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps)] if ps else None,
        })

    util = {k: v for k, v in rep['utilization'].items() if v['used'] or k in ('TRELLIS_COMB', 'TRELLIS_FF', 'DP16KD', 'TRELLIS_IO', 'DCCA', 'EHXPLLL', 'MULT18X18D')}
    fmax = {('ext_clk（外部时钟）' if 'ext_clk' in k else '50 MHz（clk）'): {'achieved_mhz': round(v['achieved'], 2), 'constraint_mhz': v['constraint']}
            for k, v in rep['fmax'].items()}
    out = {
        'schema': 'jk-fpga-layout/1',
        'source': '本文件由 fpga/rom/extract.py 从 yosys 综合与 nextpnr-ecp5 布局布线结果生成；单元位置与走线都是真实结果',
        'device': {'part': 'LFE5U-25F', 'package': 'CABGA256', 'board': 'Icepi Zero v1.4', 'cols': cols, 'rows': rows,
                   'tile_categories': cats, 'tiles': tiles},
        'tools': {'synth': 'yosys synth_ecp5', 'pnr': 'nextpnr-ecp5 --25k --package CABGA256 --seed 1'},
        'utilization': util,
        'fmax': fmax,
        'blocks': blocks,
        'cells': placed,
        'routes': {'segments': segs, 'wires_total': wires_total},
        'metal': {'layers': LAYERS, 'wires': wires, 'vias': vias, 'per_layer': dict(layer_count),
                  'note': '每根线 [X0, Y0, X1, Y1, 层, 轨道, 部分序号]；过孔 [X, Y, 下层, 上层, 部分序号, 轨道]；层次按线型分，是示意'},
        'pfu': pfu_purity(placed),
        'regions': regions(),
        'pfus': pfu_detail(cells, {b: n for n, x in nets.items() for b in x.get('bits', []) if isinstance(b, int)}),
        'balls': balls,
    }
    tests = {}
    if os.path.exists(os.path.join(B, 'test.json')):
        tests['sim'] = json.load(open(os.path.join(B, 'test.json'), encoding='utf-8'))
    if os.path.exists(os.path.join(B, 'check_jkm.txt')):
        tests['model_check'] = [l for l in open(os.path.join(B, 'check_jkm.txt'), encoding='utf-8').read().splitlines() if l.strip()]
    if os.path.exists(os.path.join(B, 'rom_table.json')):
        rt = json.load(open(os.path.join(B, 'rom_table.json'), encoding='utf-8'))
        tests['model'] = rt['model']
        from gen_jkm import strings
        S = strings()
        def frame_hex(bits):          # data 的有效字节（末尾的 0x00 不发），十六进制
            by = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, 48, 8)]
            while by and by[-1] == 0:
                by.pop()
            return ' '.join('%02X' % b for b in by)
        tests['table'] = [[r['entry'], S[k], frame_hex(r['data'])] for k, r in enumerate(rt['rows'])]
        tests['rom'] = {'rows': len(rt['rows']), 'data_cols': 48, 'const_cols': len(rt['const_cols']), 'var_cols': 48 - len(rt['const_cols']),
                        'stored_cols': len(rt['stored_cols']), 'inverted': sum(v['inverted'] for v in rt['per_rom'].values()),
                        'pos_chars': rt['pos_chars'], 'calls': rt['calls'], 'per_rom': rt['per_rom'], 'or_inputs': rt['or_inputs']}
    out['tests'] = tests
    opt = os.path.join(HERE, 'opt.json')
    if os.path.exists(opt):
        o = json.load(open(opt, encoding='utf-8'))
        keep = ('name', 'regions', 'seed', 'ok', 'area', 'box', 'pfu', 'mixed', 'hops', 'hpwl', 'detour', 'fmax')
        out['optimization'] = {'method': o.get('method'), 'findings': o.get('findings', []), 'chosen': o['best'],
                               'runs': len(o['runs']), 'ok_runs': sum(1 for r in o['runs'] if r['ok']),
                               'top': [{k: r.get(k) for k in keep} for r in o['runs'][:8]],
                               'final': {k: o['runs'][0].get(k) for k in keep}}
    with open(os.path.join(B, 'layout.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print('cells', len(placed), 'segments', len(segs), 'tiles', len(tiles), 'grid', cols, 'x', rows)
    for b in blocks:
        print(b['id'], b['synth'], b['placed'], b['centroid'], b['bbox'])
    print(fmax)


if __name__ == '__main__':
    main()
