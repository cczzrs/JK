#!/usr/bin/env python3
"""从 assets/pinyin/pinyin.jkm.json 推出 rom 表（JKRD8 §3.3），写 build/rom_table.vh、build/rom_expand.vh 与 build/rom_table.json。

- 按第 9 节的请求求值（jkm_eval.py）：从初始状态对每个输入入口做一次只注入它的请求，记下 rom 输出成员的 q；
  check_jkm.py 已核对这些值与之前的请求无关，所以这就是表中这一行。
- data 的 48 列中，各行相同且等于初值的列是常量，不存；done 各行都等于初值 1，也是常量，帧中直接补上。
- 非常量列中有些列在各行完全相同（如第 2 字节的第 6、5 位），只存一份：NV = 不同列的个数。
- 第 j 个存储位写成 ROM_MASKS 的第 j 段（N 位）：ROM_INV 第 j 位为 0 时，第 k 位为 1 表示入口 Q(k+1) 这一行这一列为 1；
  为 1 时存反相（这一列为 0 的入口），查表时取反。每批只有一根线为 1（§11.3，ok 已排除多根），所以两种写法结果相同，
  选 1 较少的一种，或门输入少。
- rom_expand.vh 给 out_tx 用：把 FIFO 读出的 NV 位与常量还原成 data 48 位 d（d[47] 是第 1 列，即第 1 字节最高位）。
"""
import json, os
from jkm_eval import JKM
from gen_jkm import OUT

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')


def main():
    m = JKM(OUT)
    ents = sorted(m.entries, key=lambda p: int(p.split('.Q')[1]))
    init = dict(m.q)
    table = []
    for e in ents:
        m.reset()
        m.request([e])
        o = m.outputs()
        table.append({'entry': e, 'data': o['data'], 'done': o['done']})
    data = m.m['output']['data']
    assert all(r['done'] == [1] == [init[m.m['output']['done'][0]]] for r in table), 'done 不是常量 1'
    var, const = [], {}
    for c in range(len(data)):
        vals = {r['data'][c] for r in table}
        if len(vals) == 1 and vals == {init[data[c]]}:
            const[c] = vals.pop()
        else:
            var.append(c)
    N = len(table)
    store, where = [], {}                          # store：不同列（取第一次出现的列号）；where：列号 → 存储位
    for c in var:
        col = tuple(r['data'][c] for r in table)
        j = next((i for i, d in enumerate(store) if d[1] == col), None)
        if j is None:
            j = len(store)
            store.append((c, col))
        where[c] = j
    NV = len(store)
    assert (N, NV) == (497, 29), (N, NV)          # top.v 的端口宽度按这两个数写
    flat, inv = 0, 0
    for j in reversed(range(NV)):
        col = store[j][1]
        neg = sum(col) * 2 > N
        bits = sum(1 << k for k, b in enumerate(col) if b != neg)
        flat = (flat << N) | bits
        inv = (inv << 1) | neg
    os.makedirs(B, exist_ok=True)
    with open(os.path.join(B, 'rom_table.vh'), 'w') as f:
        f.write('// 由 gen_rom_v.py 从 assets/pinyin/pinyin.jkm.json 推出，勿手改\n')
        f.write('localparam N = %d, NV = %d;\n' % (N, NV))
        f.write("localparam [%d:0] ROM_INV = %d'h%x;\n" % (NV - 1, NV, inv))
        f.write("localparam [%d:0] ROM_MASKS = %d'h%0*x;\n" % (N * NV - 1, N * NV, (N * NV + 3) // 4, flat))
    with open(os.path.join(B, 'rom_expand.vh'), 'w') as f:
        f.write('// 由 gen_rom_v.py 生成：data 第 c 列 → d[47-c]；常量列直接赋值，其余取 FIFO 读出的第 j 位\n')
        for c in range(len(data)):
            src = "1'b%d" % const[c] if c in const else 'rdata[%d]' % where[c]
            f.write('assign d[%d] = %s;\n' % (47 - c, src))
    json.dump({'model': 'assets/pinyin/pinyin.jkm.json', 'var_cols': var, 'stored_cols': [c for c, _ in store], 'inverted': [bool(inv >> j & 1) for j in range(NV)], 'const_cols': const, 'rows': table},
              open(os.path.join(B, 'rom_table.json'), 'w'), ensure_ascii=False)
    print('表：%d 行；data 48 列中常量 %d 列（%s），非常量 %d 列，其中不同的 %d 列写入 build/rom_table.vh（%d 列存反相）；done=1 为常量；或门输入共 %d' %
          (N, len(const), ','.join('%d=%d' % kv for kv in sorted(const.items())), len(var), NV, bin(inv).count('1'), bin(flat).count('1')))


if __name__ == '__main__':
    main()
