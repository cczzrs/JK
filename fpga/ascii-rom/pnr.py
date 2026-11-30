#!/usr/bin/env python3
"""按不同的引脚、分区约束、布局器、布线器与种子批量布局布线，按 metrics.py 的指标比较。

用法：python3 pnr.py stage1 | stage2 | final
结果写在 build/runs/<名称>/，汇总写在 build/runs/summary.json。
"""
import json, os, subprocess, sys, itertools, time
from metrics import measure

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')
RUNS = os.path.join(B, 'runs')

# 引脚组：clk 固定在 M1（官方 LPF）；其余取自官方 v1.4 LPF 中的 GPIO 焊球
PINS = {
    'P0': {'clk_in': 'G3', 'step': 'R2', 'clk_out': 'K3', 'sdo': 'T2'},   # gpio[0]、gpio[3]、gpio[1]、gpio[2]
    'P1': {'clk_in': 'L2', 'step': 'L1', 'clk_out': 'J1', 'sdo': 'J2'},   # gpio[10]、gpio[24]、gpio[9]、gpio[25]：紧挨 EBR 所在的第 25 行
}
GPIO = {'G3': 0, 'R2': 3, 'K3': 1, 'T2': 2, 'L2': 10, 'L1': 24, 'J1': 9, 'J2': 25}

# 分区约束：区域为 (x0, y0, x1, y1)，含端点
FLOOR = {
    'F0': None,
    'F2': {'all': (2, 19, 14, 31)},
    'F1': {'u_out': (2, 20, 4, 24), 'u_fifo': (2, 21, 7, 28), 'u_sched': (2, 20, 9, 30),
           'u_src': (5, 26, 9, 30), 'u_input': (10, 26, 14, 31), 'u_front': (8, 20, 14, 24)},
    'F4': {'all': (2, 20, 12, 30)},
    'F5': {'all': (2, 20, 11, 29)},
    'F6': {'all': (2, 20, 10, 29)},
    'F7': {'all': (2, 21, 10, 28)},
    'F1b': {'u_out': (2, 19, 5, 26), 'u_fifo': (2, 19, 8, 29), 'u_sched': (2, 19, 12, 31),
            'u_src': (5, 24, 10, 31), 'u_input': (8, 24, 14, 31), 'u_front': (6, 19, 14, 26)},
    # 互不重叠的分块区域：每个 PFU 格只会放一个部分的单元
    'U1': {'u_out': (2, 20, 3, 24), 'u_fifo': (4, 20, 8, 24), 'u_sched': (9, 22, 9, 24),
           'u_src': (2, 26, 5, 30), 'u_front': (6, 26, 10, 30), 'u_input': (11, 26, 17, 30)},
    'U2': {'u_out': (2, 21, 3, 24), 'u_fifo': (4, 20, 7, 24), 'u_sched': (8, 23, 8, 24),
           'u_src': (2, 26, 5, 29), 'u_front': (6, 26, 9, 31), 'u_input': (10, 26, 15, 30)},
    'U3': {'u_out': (2, 20, 3, 24), 'u_fifo': (4, 20, 8, 24), 'u_sched': (9, 23, 10, 24),
           'u_src': (2, 26, 6, 29), 'u_front': (7, 26, 11, 30), 'u_input': (9, 18, 14, 22)},
    'F3': {'u_out': (2, 21, 4, 24), 'u_fifo': (2, 22, 6, 27), 'u_sched': (2, 21, 8, 28),
           'u_src': (7, 26, 10, 29), 'u_input': (7, 20, 11, 24), 'u_front': (11, 21, 15, 29)},
}


def lpf(pins):
    s = ['SYSCONFIG CONFIG_IOVOLTAGE=3.3 COMPRESS_CONFIG=ON MCCLK_FREQ=62 MASTER_SPI_PORT=ENABLE SLAVE_SPI_PORT=DISABLE SLAVE_PARALLEL_PORT=DISABLE;',
         'LOCATE COMP "clk" SITE "M1";', 'IOBUF  PORT "clk" IO_TYPE=LVCMOS33 PULLMODE=NONE;', 'FREQUENCY PORT "clk" 50 MHZ;']
    for port, site in pins.items():
        s.append('LOCATE COMP "%s" SITE "%s"; # gpio[%d]' % (port, site, GPIO[site]))
        s.append('IOBUF  PORT "%s" IO_TYPE=LVCMOS33%s;' % (port, ' PULLMODE=DOWN' if port in ('clk_in', 'step') else ''))
    s.append('FREQUENCY PORT "clk_in" 50 MHZ;')
    return '\n'.join(s) + '\n'


def preplace(fp):
    lines = ['# 由 pnr.py 生成：把各部分的单元约束在矩形区域内']
    for name, (x0, y0, x1, y1) in fp.items():
        lines.append('ctx.createRectangularRegion("%s", %d, %d, %d, %d)' % (name, x0, y0, x1, y1))
    lines.append('for cname, cell in ctx.cells:')
    lines.append('    p = cname.split(".")[0]')
    lines.append('    if cell.type in ("TRELLIS_IO", "DCCA", "DP16KD", "VCC", "GND"):')
    lines.append('        continue')
    if 'all' in fp:
        lines.append('    ctx.constrainCellToRegion(cname, "all")')
    else:
        lines.append('    if "CCU2C" in cname: p = "u_fifo"')
        lines.append('    if p in %r:' % list(fp.keys()))
        lines.append('        ctx.constrainCellToRegion(cname, p)')
    return '\n'.join(lines) + '\n'


def run(name, pins='P0', floor='F0', placer='heap', router='router1', seed=1, extra=()):
    out = os.path.join(RUNS, name)
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, 'top.lpf'), 'w').write(lpf(PINS[pins]))
    cmd = ['nextpnr-ecp5', '--25k', '--package', 'CABGA256', '--lpf', os.path.join(out, 'top.lpf'),
           '--json', os.path.join(B, 'top.json'), '--write', os.path.join(out, 'routed.json'),
           '--report', os.path.join(out, 'report.json'), '--textcfg', os.path.join(out, 'top.config'),
           '--placer', placer, '--router', router, '--seed', str(seed)] + list(extra)
    if FLOOR[floor]:
        open(os.path.join(out, 'pre.py'), 'w').write(preplace(FLOOR[floor]))
        cmd += [os.environ.get('PRE_FLAG', '--pre-place'), os.path.join(out, 'pre.py')]
    t = time.time()
    r = subprocess.run(cmd, stdout=open(os.path.join(out, 'nextpnr.log'), 'w'), stderr=subprocess.STDOUT)
    res = {'name': name, 'pins': pins, 'floor': floor, 'placer': placer, 'router': router, 'seed': seed, 'extra': list(extra),
           'ok': r.returncode == 0, 'seconds': round(time.time() - t, 1)}
    if r.returncode == 0:
        m = measure(os.path.join(out, 'routed.json'), os.path.join(out, 'report.json'))
        res.update({'area': m['design_box'][4], 'occupied': m['design_box'][5], 'box': m['design_box'][:4],
                    'hops': m['hops'], 'hpwl': m['hpwl'], 'detour': m['detour'], 'fmax': m['fmax'],
                    'blocks': {k: v[:5] if v else None for k, v in m['blocks'].items()}})
    print(json.dumps({k: res.get(k) for k in ('name', 'ok', 'seconds', 'area', 'occupied', 'hops', 'detour', 'fmax')}, ensure_ascii=False), flush=True)
    return res


def score(r):
    """越小越好：两个时钟域都要满足 50 MHz；先比占用范围，再比总跳数"""
    if not r.get('ok') or min(r['fmax'].values()) < 50:
        return float('inf')
    return r['area'] * 10 + r['hops']


def save(results, tag):
    path = os.path.join(RUNS, 'summary.json')
    allr = json.load(open(path)) if os.path.exists(path) else {}
    allr[tag] = results
    json.dump(allr, open(path, 'w'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    stage = sys.argv[1] if len(sys.argv) > 1 else 'stage1'
    os.makedirs(RUNS, exist_ok=True)
    if stage == 'stage1':
        res = [run('s1_%s_%s' % (p, f), p, f) for p in PINS for f in FLOOR]
    elif stage == 'stage1b':
        res = [run('s1b_P1_%s' % f, 'P1', f) for f in ('F4', 'F5', 'F6', 'F7', 'F1b')]
    elif stage == 'stage2':
        pins, floor = sys.argv[2], sys.argv[3]
        res = [run('s2_%s_%s_%s_%s_%d' % (pins, floor, pl, ro, sd), pins, floor, pl, ro, sd)
               for pl, ro, sd in itertools.product(('heap', 'sa'), ('router1', 'router2'), range(1, 5))]
    else:
        sys.exit('unknown stage')
    res.sort(key=score)
    save(res, stage)
    print('best:', json.dumps(res[0], ensure_ascii=False))
