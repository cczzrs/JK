# nextpnr-ecp5 --pre-place 脚本（由 pnr.py 的方案 O2Q2S10I8F14 生成，比较见 opt.json）：
# 五个部分与前置 JKM 占位各占一条互不重叠、彼此紧挨的竖带（含端点），从芯片左边的引脚往右依次是：
# 引脚 - 输出 - 流程调度 - FIFO 队列 - 源数据存储 - 输入触发 - 前置 JKM 占位（用户 2026-11-29 指定的顺序）。
# 竖带都在两行 EBR（Y25、Y37）之间的 Y26—36，EBR 只贴在区域的上下边，不在中间。每个 PFU 格只会放一个部分的单元。
#
#   X0   X2–3  X4     X5–6   X7–16      X17–24    X25–38
#   ─────────────── Y25：EBR（FIFO 的 2 块 DP16KD 在这一行）───────────────
#   引脚 输出  流程调度 FIFO  源数据存储  输入触发  前置 JKM 占位     ← Y26–36
#
# 引脚、全局时钟缓冲与 EBR 不约束，由布局器放在离区域最近的位置。
# 进位链的首尾单元由 nextpnr 补出、没有模块前缀，part() 沿连线判定归属（见 owner.py）。
# 由 pnr.py 生成：各部分约束在各自的竖带内，引脚、全局时钟缓冲与 EBR 不约束
def chain_owner(ctx):
    nets = {}
    for cname, cell in ctx.cells:
        if cname.startswith("$nextpnr_CCU2C"):
            for pname, port in cell.ports:
                if port.net is not None:
                    nets.setdefault(cname.split("$CCU2")[0], set()).add(port.net.name)
    own = {}
    for base, ns in nets.items():
        for nn in ns:
            net = ctx.nets[nn]
            names = ([net.driver.cell.name] if net.driver.cell is not None else []) + [u.cell.name for u in net.users]
            for n in names:
                if n.startswith("u_"):
                    own[base] = n.split(".")[0]
    return own
OWN = chain_owner(ctx)
def part(cname):
    if cname.startswith("$nextpnr_CCU2C"):
        return OWN.get(cname.split("$CCU2")[0])
    return cname.split(".")[0]

ctx.createRectangularRegion("u_out", 2, 26, 3, 36)
ctx.createRectangularRegion("u_sched", 4, 26, 4, 36)
ctx.createRectangularRegion("u_fifo", 5, 26, 6, 36)
ctx.createRectangularRegion("u_src", 7, 26, 16, 36)
ctx.createRectangularRegion("u_input", 17, 26, 24, 36)
ctx.createRectangularRegion("u_front", 25, 26, 38, 36)
for cname, cell in ctx.cells:
    if cell.type in ("TRELLIS_IO", "DCCA", "DP16KD", "VCC", "GND"):
        continue
    p = part(cname)
    if p in ['u_out', 'u_sched', 'u_fifo', 'u_src', 'u_input', 'u_front']:
        ctx.constrainCellToRegion(cname, p)
