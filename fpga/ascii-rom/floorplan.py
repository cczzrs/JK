# nextpnr-ecp5 --pre-place 脚本：五个部分与前置调用各占一条互不重叠、彼此紧挨的竖带（含端点），
# 从芯片左边的引脚往右依次是：引脚 - 输出 - 流程调度 - FIFO 队列 - 源数据存储 - 输入触发 - 前置调用（用户 2026-11-29 指定的顺序）。
# 竖带都在 EBR 第 25 行的下方（Y26–35），EBR 只贴在区域的上边，不在中间。每个 PFU 格只会放一个部分的单元。
# 2026-11-29 前置占位换成前置调用（../front_call.v）后：FIFO 加了将满判定，放宽到 3 列；前置调用 8 列。早先的比较见 opt.json（分区 E3）。
#
#   X0   X2    X3     X4–6   X7–8     X9–11     X12–19
#   ───────────── Y25：EBR（FIFO 的 DP16KD 在这一行）─────────────
#   引脚 输出 流程调度 FIFO  源数据存储 输入触发 前置调用     ← Y26–35
#
# 引脚、全局时钟缓冲与 EBR 不约束，由布局器放在离区域最近的位置。
# 进位链的首尾单元由 nextpnr 补出、没有模块前缀，part() 沿连线判定归属（见 ../owner.py）。
def chain_owner(ctx):
    nets = {}
    for cname, cell in ctx.cells:
        if cname.startswith("$nextpnr_CCU2C"):
            for pname, port in cell.ports:
                if port.net is not None and not port.net.name.startswith("$PACKER_"):   # 常量网连着所有模块，不能用来判定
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

REGIONS = {
    'u_out':   (2, 26, 2, 35),
    'u_sched': (3, 26, 3, 35),
    'u_fifo':  (4, 26, 6, 35),
    'u_src':   (7, 26, 8, 35),
    'u_input': (9, 26, 11, 35),
    'u_front': (12, 26, 19, 35),
}
for name, (x0, y0, x1, y1) in REGIONS.items():
    ctx.createRectangularRegion(name, x0, y0, x1, y1)
for cname, cell in ctx.cells:
    if cell.type in ("TRELLIS_IO", "DCCA", "DP16KD", "VCC", "GND"):
        continue
    p = part(cname)
    if p in REGIONS:
        ctx.constrainCellToRegion(cname, p)
