#!/usr/bin/env python3
"""按不同的竖带分区与种子批量布局布线，按 metrics.py 的指标比较（与 fpga/ascii-rom/pnr.py 同一套做法）。

竖带顺序固定为用户 2026-11-29 指定的：引脚 - 输出 - 流程调度 - FIFO 队列 - 源数据存储 - 输入触发 - 前置 JKM 占位，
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
# 方案名 O<输出列数>Q<FIFO 列数>S<源数据存储列数>I<输入触发列数>F<前置占位列数>；流程调度固定 1 列（与 ascii-rom 相同）。
# 都放在两行 EBR（Y25、Y37）之间的 Y26—36（11 行），EBR 贴上下两边
PLANS = {'O%dQ%dS%dI%dF%d' % (o, q, a, b, c): (26, 36, (o, 1, q, a, b, c))
         for o in (2, 3) for q in (2, 3) for a in range(9, 17) for b in range(7, 14) for c in range(12, 19)}


METHOD = ('竖带顺序固定（引脚-输出-流程调度-FIFO-源数据存储-输入触发-前置占位），在 Y26—36 内改变各带列数与种子，'
          'heap 布局器、router2；得分 = 外接框面积 × 10 ＋ 总跳数，只比两个时钟域都满足 50 MHz 且没有混放 PFU 的结果')
# 以下数字来自本目录在 2026-11-29 的实际运行（较早几轮的运行目录已删除，数字取自当时的输出）
FINDINGS = [
    '一拍完成一次请求（v、multi、ok 与查表结果同在一个 clk_in 周期内）：15 次布局布线 clk_in 只有 36.8—41.1 MHz，'
    '关键路径是前置占位 → 通知线（497 根，扇出到输入触发与源数据存储）→ 9 级判多树 → ok → FIFO 写指针进位链；换分区与种子都过不了 50 MHz',
    '改为两拍：第一拍记下 v、multi 与查表结果 q，第二拍求 ok 并写 FIFO；clk_in 升到 48.9—51.4 MHz，关键路径剩下占位的门控 s1（扇出 497）与通知线布线',
    '前置占位改为由触发器直接驱动通知线（多 497 个触发器，不算进 rom 设计）后，clk_in 到 52—64 MHz；占位带需要 14 列，12 列时常因放不下而失败',
    '表中 9 列与别的列完全相同，只存一份（38 → 29 位）；1 多于一半的 5 列存反相：FIFO 从 3 块 EBR 降到 2 块，源数据存储从 1095 降到 858 个 LUT4',
    'nextpnr 为进位链补出的首尾单元没有模块前缀；输出模块也有进位链，按连线判定归属（owner.py），否则它们会被约束进 FIFO 带并造成混放',
    '源数据存储 10 列、输入触发 8 列是能放下的最窄宽度（9 列、7 列时布局器在容量检查阶段即失败）',
]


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
           '--placer', placer, '--router', router, '--seed', str(seed),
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
    """越小越好：两个时钟域都要满足 50 MHz、不混放；先比占用范围，再比总跳数"""
    if not r.get('ok') or min(r['fmax'].values()) < 50 or r['mixed']:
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
