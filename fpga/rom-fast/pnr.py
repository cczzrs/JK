#!/usr/bin/env python3
"""按不同的竖带分区与种子批量布局布线，按 metrics.py 的指标比较（与 fpga/pinyin/pnr.py 同一套做法）。

竖带顺序固定为用户 2026-11-29 指定的：引脚 - 输出 - 流程调度 - FIFO 队列 - 源数据存储 - 输入触发 - 前置调用，
各带互不重叠、彼此紧挨，每个 PFU 格只放一个部分。分区方案只给出各带的宽度（列数）与行范围。
用法：python3 pnr.py sweep | seeds <方案> | one <方案> <种子>（可并行）| collect
结果写在 build/runs/<名称>/，汇总写在 opt.json。
"""
import json, os, subprocess, sys, time
from metrics import measure
from purity import check
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))   # ../owner.py 两个实例共用
from owner import PRE

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')
RUNS = os.path.join(B, 'runs')
ORDER = ('u_out', 'u_sched', 'u_fifo', 'u_src', 'u_input', 'u_front')

# 方案：(y0, y1, 各带列数)；y 含端点，带从 X2 起往右排
# 方案名 O<输出列数>Q<FIFO 列数>S<源数据存储列数>I<输入触发列数>F<前置调用列数>；流程调度固定 1 列。
# 都放在两行 EBR（Y25、Y37）之间的 Y26—36（11 行），EBR 贴上下两边。列数范围按综合结果估：
# 源数据存储约 820 个 LUT4＋189 个触发器、输入触发约 820 个 LUT4、前置调用约 850 个 LUT4＋784 个触发器（每列 11 个 PFU、88 个 LUT4）
PLANS = {'O%dQ%dS%dI%dF%d' % (o, q, a, b, c): (26, 36, (o, 1, q, a, b, c))
         for o in (2, 3) for q in (2, 3, 4, 5) for a in range(10, 15) for b in range(9, 13) for c in range(12, 20)}


METHOD = ('竖带顺序固定（引脚-输出-流程调度-FIFO-源数据存储-输入触发-前置调用），在 Y26—36 内改变各带列数与种子，'
          'heap 布局器、router2；得分 = 外接框面积 × 10 ＋ 总跳数，只比 50 MHz 域满足 50 MHz、读侧 clk_rd 满足 100 MHz 且没有混放 PFU 的结果')
FINDINGS = []


def regions(plan):
    y0, y1, widths = PLANS[plan]
    r, x = {}, 2
    for name, w in zip(ORDER, widths):
        r[name] = (x, y0, x + w - 1, y1)
        x += w
    return r


def preplace(reg):
    s = ['# 由 pnr.py 生成：各部分约束在各自的竖带内，引脚、全局时钟缓冲与 EBR 不约束']
    s += [PRE]
    s += ['ctx.createRectangularRegion("%s", %d, %d, %d, %d)' % ((n,) + v) for n, v in reg.items()]
    s += ['for cname, cell in ctx.cells:',
          '    if cell.type in ("TRELLIS_IO", "DCCA", "DP16KD", "VCC", "GND"):',
          '        continue',
          '    p = part(cname)',
          '    if p in %r:' % list(reg),
          '        ctx.constrainCellToRegion(cname, p)']
    return '\n'.join(s) + '\n'


def run(plan, seed, placer='heap', router='router2'):
    name = '%s_s%d' % (plan, seed)
    out = os.path.join(RUNS, name)
    os.makedirs(out, exist_ok=True)
    reg = regions(plan)
    open(os.path.join(out, 'pre.py'), 'w').write(preplace(reg))
    cmd = ['nextpnr-ecp5', '--25k', '--package', 'CABGA256', '--lpf', os.path.join(HERE, 'top.lpf'),
           '--json', os.path.join(B, 'top.json'), '--pre-place', os.path.join(out, 'pre.py'),
           '--placer', placer, '--router', router, '--seed', str(seed), '--timing-allow-fail',
           '--write', os.path.join(out, 'routed.json'), '--report', os.path.join(out, 'report.json'),
           '--textcfg', os.path.join(out, 'top.config')]
    t = time.time()
    try:
        r = subprocess.run(cmd, stdout=open(os.path.join(out, 'nextpnr.log'), 'w'), stderr=subprocess.STDOUT, timeout=900)
        rc = r.returncode
    except subprocess.TimeoutExpired:
        rc = 'timeout'
    res = {'name': name, 'plan': plan, 'regions': reg, 'seed': seed, 'ok': rc == 0, 'seconds': round(time.time() - t, 1)}
    if rc == 0:
        m = measure(os.path.join(out, 'routed.json'), os.path.join(out, 'report.json'))
        tiles, mixed = check(os.path.join(out, 'routed.json'))
        res.update({'area': m['design_box'][4], 'box': m['design_box'][:4], 'hops': m['hops'], 'hpwl': m['hpwl'],
                    'detour': m['detour'], 'fmax': m['fmax'], 'pfu': tiles, 'mixed': len(mixed)})
    json.dump(res, open(os.path.join(out, 'res.json'), 'w'), ensure_ascii=False)
    print(json.dumps({k: res.get(k) for k in ('name', 'ok', 'seconds', 'area', 'pfu', 'mixed', 'hops', 'fmax')}, ensure_ascii=False), flush=True)
    return res


def score(r):
    """越小越好：50 MHz 时钟域要满足 50 MHz、不混放；先比占用范围，再比总跳数（外部时钟域只报告最高频率）"""
    if not r.get('ok') or r['fmax'].get('clk50', 0) < 50 or r['fmax'].get('clk_rd', 0) < 100 or r['mixed']:
        return float('inf')
    return r['area'] * 10 + r['hops']


def collect():
    """从 build/runs/*/res.json 重建 opt.json（并行运行时各进程不写 opt.json，避免互相覆盖）"""
    res = []
    for d in sorted(os.listdir(RUNS)):
        f = os.path.join(RUNS, d, 'res.json')
        if os.path.exists(f):
            res.append(json.load(open(f)))
    save(res, replace=True)


def save(res, replace=False):
    path = os.path.join(HERE, 'opt.json')
    allr = {'runs': []} if replace or not os.path.exists(path) else json.load(open(path))
    allr['runs'] = [x for x in allr['runs'] if x['name'] not in {r['name'] for r in res}] + res
    allr['runs'].sort(key=score)
    allr['method'] = METHOD
    allr['findings'] = FINDINGS
    allr['best'] = allr['runs'][0]['name']
    json.dump(allr, open(path, 'w'), ensure_ascii=False, indent=1)
    print('best:', allr['best'])


if __name__ == '__main__':
    os.makedirs(RUNS, exist_ok=True)
    a = sys.argv[1:]
    if a[0] == 'sweep':
        res = [run(p, 1) for p in (a[1:] or PLANS)]
    elif a[0] == 'seeds':
        res = [run(a[1], s) for s in range(1, 6)]
    elif a[0] == 'collect':
        collect()
        sys.exit()
    else:
        res = [run(a[1], int(a[2]))]
        sys.exit()                 # 单次运行可能并行，只写 res.json，之后用 collect 汇总
    save(res)
