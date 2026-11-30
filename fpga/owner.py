#!/usr/bin/env python3
"""单元归属：带模块前缀（u_xxx.）的单元属于该模块；nextpnr 为进位链补的首尾单元（$nextpnr_CCU2C_k$CCU2_COMB0/1）
没有前缀，沿它们的连线找到链上带前缀的单元，归到同一模块（FIFO、输出与前置调用都有进位链，
所以按连线判定；两个实例共用）。PRE 是同一判定在 nextpnr --pre-place 脚本里的写法。"""


def owners(cells):
    """cells：routed.json 的 modules.top.cells；返回 {单元名: 'u_xxx' 或 None}"""
    bit_cells, const = {}, set()
    for n, c in cells.items():
        for bits in c['connections'].values():
            for b in bits:
                if isinstance(b, int):
                    bit_cells.setdefault(b, set()).add(n)
                    if c['type'] in ('VCC', 'GND'):
                        const.add(b)       # 常量网连着所有模块，不能用来判定
    own, extra = {}, {}
    for n, c in cells.items():
        if n.startswith('u_'):
            own[n] = n.split('.')[0]
        elif n.startswith('$nextpnr_CCU2C'):
            base = n.split('$CCU2')[0]
            for bits in c['connections'].values():
                for b in bits:
                    if isinstance(b, int) and b not in const:
                        for m in bit_cells.get(b, ()):
                            if m.startswith('u_'):
                                extra[base] = m.split('.')[0]
    for n in cells:
        if n not in own:
            own[n] = extra.get(n.split('$CCU2')[0]) if n.startswith('$nextpnr_CCU2C') else None
    return own


PRE = '''def chain_owner(ctx):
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
'''
