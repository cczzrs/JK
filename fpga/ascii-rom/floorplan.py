# nextpnr-ecp5 --pre-place 脚本：五个部分与前置 JKM 占位各占一条互不重叠、彼此紧挨的竖带（含端点），
# 从芯片左边的引脚往右依次是：引脚 - 输出 - 流程调度 - FIFO 队列 - 源数据存储 - 输入触发 - 前置 JKM 占位（用户 2026-11-29 指定的顺序）。
# 竖带都在 EBR 第 25 行的下方（Y26–35），EBR 只贴在区域的上边，不在中间。每个 PFU 格只会放一个部分的单元。
# 比较见 opt.json（分区 E3）。
#
#   X0   X2    X3     X4–5   X6–7     X8–10     X11–12
#   ───────────── Y25：EBR（FIFO 的 DP16KD 在这一行）─────────────
#   引脚 输出 流程调度 FIFO  源数据存储 输入触发 前置 JKM 占位     ← Y26–35
#
# 引脚、全局时钟缓冲与 EBR 不约束，由布局器放在离区域最近的位置。
REGIONS = {
    'u_out':   (2, 26, 2, 35),
    'u_sched': (3, 26, 3, 35),
    'u_fifo':  (4, 26, 5, 35),
    'u_src':   (6, 26, 7, 35),
    'u_input': (8, 26, 10, 35),
    'u_front': (11, 26, 12, 35),
}
for name, (x0, y0, x1, y1) in REGIONS.items():
    ctx.createRectangularRegion(name, x0, y0, x1, y1)
for cname, cell in ctx.cells:
    if cell.type in ("TRELLIS_IO", "DCCA", "DP16KD", "VCC", "GND"):
        continue
    p = "u_fifo" if "CCU2C" in cname else cname.split(".")[0]
    if p in REGIONS:
        ctx.constrainCellToRegion(cname, p)
