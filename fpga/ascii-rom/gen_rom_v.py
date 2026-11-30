#!/usr/bin/env python3
"""从 ASCII.jkm.json 推出 rom 表（JKRD8 §3.3），写成 build/rom_table.vh 与 build/rom_table.json。

- 按第 9 节的请求求值：从初始状态对每个输入入口做一次只注入它的请求，记下 rom 输出成员的 q；
  check_jkm.py 已核对这些值与之前的请求无关，所以这就是表中这一行。
- 检查 B7 与 done 在各行相同且等于初值（运行端把它们当常量，不生成寄存器，帧中直接补上）。
- 非常量的 7 位写成 ROM_MASKS：第 j 段 128 位，第 k 位为 1 表示入口 Q(k+1) 这一行的第 j 位为 1。
"""
import json, os
from check_jkm import PATH, load, check_struct, Model

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, 'build')


def main():
    m, root, nodes = load(PATH)
    order, anc, entries = check_struct(m, root, nodes)
    entries.sort(key=lambda s: int(s[1:]))
    data = [p.split('.')[1] for p in m['output']['data']]
    done = [p.split('.')[1] for p in m['output']['done']]
    table = []
    for e in entries:
        md = Model(nodes, order, anc)
        md.request([e])
        table.append({'entry': 'G1.' + e, 'data': [md.q[n] for n in data], 'done': [md.q[n] for n in done]})
    init = {n: x['q'] for n, x in nodes.items()}
    assert all(r['data'][0] == init[data[0]] == 0 for r in table), 'B7 不是常量 0'
    assert all(r['done'] == [init[done[0]]] == [1] for r in table), 'done 不是常量 1'
    masks = []
    for j in range(7):                       # j = 0 是 B0，对应 data 的最后一个成员
        col = len(data) - 1 - j
        bits = 0
        for k, r in enumerate(table):
            if r['data'][col]:
                bits |= 1 << k
        masks.append(bits)
    flat = 0
    for j in reversed(range(7)):
        flat = (flat << 128) | masks[j]
    os.makedirs(B, exist_ok=True)
    with open(os.path.join(B, 'rom_table.vh'), 'w') as f:
        f.write('// 由 gen_rom_v.py 从 assets/ascii-bit-design/ASCII.jkm.json 推出，勿手改\n')
        f.write("localparam [895:0] ROM_MASKS = 896'h%0224x;\n" % flat)
    json.dump({'model': 'assets/ascii-bit-design/ASCII.jkm.json', 'rows': table}, open(os.path.join(B, 'rom_table.json'), 'w'), ensure_ascii=False)
    print('表：%d 行，常量位 B7=0、done=1，非常量 7 位已写入 build/rom_table.vh' % len(table))


if __name__ == '__main__':
    main()
