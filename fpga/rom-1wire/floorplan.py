# nextpnr-ecp5 --pre-place 脚本（由 pnr.py 的方案 O3Q3S11I11F16 生成，种子见 build.sh，比较见 opt.json）：
# 五个部分与前置调用各占一条互不重叠、彼此紧挨的竖带（含端点），从芯片左边的引脚往右依次是：
# 引脚 - 输出 - 流程调度 - FIFO 队列（jiang.pinyin.FIFO）- 源数据存储 - 输入触发 - 前置调用（同 fpga/rom）。
# 竖带都在两行 EBR（Y25、Y37）之间的 Y26—36。读侧换成 PLL 时钟后，输出带要 3 列（2 列时放不下）。
#
#   X0   X2–4  X5     X6–8   X9–19      X20–30    X31–46
#   引脚 输出  流程调度 FIFO  源数据存储  输入触发  前置调用     ← Y26–36
# 由 pnr.py 生成：各部分约束在各自的竖带内，引脚、全局时钟缓冲与 EBR 不约束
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

ctx.createRectangularRegion("u_out", 2, 26, 4, 36)
ctx.createRectangularRegion("u_sched", 5, 26, 5, 36)
ctx.createRectangularRegion("u_fifo", 6, 26, 8, 36)
ctx.createRectangularRegion("u_src", 9, 26, 19, 36)
ctx.createRectangularRegion("u_input", 20, 26, 30, 36)
ctx.createRectangularRegion("u_front", 31, 26, 46, 36)
for cname, cell in ctx.cells:
    if cell.type in ("TRELLIS_IO", "DCCA", "DP16KD", "VCC", "GND"):
        continue
    p = part(cname)
    if p in ['u_out', 'u_sched', 'u_fifo', 'u_src', 'u_input', 'u_front']:
        ctx.constrainCellToRegion(cname, p)
