#!/usr/bin/env python3
"""从 assets/rom/rom.jkm.json 按模型的层级生成源数据存储（u_src），写 build/rom_src.v、build/rom_expand.vh、build/rom_table.json。

层级与模型一一对应（JKRD8 §10.1；rom 结构按 §3.3 生成或门查表）：
  rom_pinyin   G2：595 根通知线中的 467 根拼音线 → 53 根“位置字符”线，每根是触发它的拼音入口线取或；
  rom_call     159 个级联点：每根是触发它的位置字符线与单字符入口线取或（G1 的直接成员）；
  rom_ascii1—6 G3—G8：输入是各自的级联点线，每个存储位是“这一列为 1（或存反相时为 0）”的入口线取或。
  rom_src      把三层连起来：级联点线打一拍（两拍流水的第一拍），查表结果再打一拍。
表与常量：按第 9 节对 595 个入口各求一次值（jkm_eval.py），data 48 列中各行相同且等于初值的是常量，不存；
各行完全相同的列只存一份（NV 位）。生成后在 Python 里按生成的连线对 595 个入口逐个求值，必须与表相同。
"""
import copy, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, '..', 'pinyin'))
from jkm_eval import JKM
from gen_jkm import OUT

B = os.path.join(HERE, 'build')


def main():
    m = JKM(OUT)
    g1 = m.m['roots'][0]
    ents = ['G1.' + q for q in m.m['input']['G1.transaction_any']]
    N = len(ents)
    line = {e: k for k, e in enumerate(ents)}
    init = dict(m.q)
    data = m.m['output']['data']
    table = []
    for e in ents:
        m.reset()
        m.request([e])
        o = m.outputs()
        assert o['done'] == [1]
        table.append(o['data'])
    assert init[m.m['output']['done'][0]] == 1
    var, const = [], {}
    for c in range(len(data)):
        vals = {r[c] for r in table}
        if len(vals) == 1 and vals == {init[data[c]]}:
            const[c] = vals.pop()
        else:
            var.append(c)
    store, where = [], {}
    for c in var:
        col = tuple(r[c] for r in table)
        j = next((i for i, d in enumerate(store) if d[1] == col), None)
        if j is None:
            j = len(store)
            store.append((c, col))
        where[c] = j
    NV = len(store)

    subs = {x['id']: x for x in g1['members'] if 'members' in x}
    direct = [x for x in g1['members'] if 'members' not in x]
    # G2：入口 → G1 线；位置字符 → 线集合
    g2 = subs['G2']
    p2line = {x['id']: line[x['trigger']['any'][0]] for x in g2['members'] if x['id'] in g2['trigger']['transaction_any']}
    sel = [x for x in g2['members'] if x['id'] not in p2line]
    sel_ix = {'G1.G2.' + x['id']: i for i, x in enumerate(sel)}
    sel_lines = [sorted(p2line[q] for q in x['trigger']['any']) for x in sel]
    # 级联点
    calls = [x for x in direct if x.get('pro', {}).get('tag', [''])[0] == 'call']
    call_ix = {'G1.' + x['id']: i for i, x in enumerate(calls)}
    call_in = [([sel_ix[r] for r in x['trigger']['any'] if r in sel_ix], sorted(line[r] for r in x['trigger']['any'] if r in line)) for x in calls]
    # 每列（data 第 c 位）来自哪份 rom 的哪个节点
    src_of = {}
    for x in direct:
        tg = x.get('pro', {}).get('tag', [])
        if tg[:1] and tg[0].startswith('byte'):
            gid, q = x['sources']['s'][0].split('.')[1:]
            src_of['G1.' + x['id']] = (gid, q)
    # 每份 rom 单独求值（§3.3 的表）：入口 → 输出节点的值
    copies = []
    for i in range(1, 7):
        gid = 'G%d' % (i + 2)
        r = copy.deepcopy(subs[gid])
        up = {x['id']: call_ix[x['trigger']['any'][0]] for x in r['members'] if x['id'] in r['trigger']['transaction_any']}
        r['id'] = 'G1'
        for x in r['members']:
            if x['id'] in up:
                x['trigger'] = {'any': []}
        sub = JKM({'jkm': 'T', 'version': '8.0.0', 'threads': ['main'], 'input': {'G1.transaction_any': r['trigger']['transaction_any']},
                   'output': {}, 'roots': [r]})
        val = {}
        for q in r['trigger']['transaction_any']:
            sub.reset()
            sub.request(['G1.' + q])
            val[q] = {p.split('.')[1]: v for p, v in sub.q.items()}
        copies.append((gid, up, val))
    # 存储位 j：取它第一次出现的列 c，找到所在的 rom 与节点；按这份 rom 的入口写或门
    bits = {gid: [] for gid, _, _ in copies}          # gid → [(j, 存反相, [级联点序号])]
    for j, (c, col) in enumerate(store):
        gid, node = src_of[data[c]]
        _, up, val = next(t for t in copies if t[0] == gid)
        ones = [q for q in up if val[q][node] == 1]
        neg = len(ones) * 2 > len(up)
        terms = sorted(up[q] for q in up if (val[q][node] == 1) != neg)
        bits[gid].append((j, neg, terms))

    # Python 里按生成的连线逐入口求值，必须与表相同
    for k in range(N):
        s = [int(k in ls) for ls in sel_lines]
        cl = [int(any(s[a] for a in sa) or k in la) for sa, la in call_in]
        q = [0] * NV
        for gid, bl in bits.items():
            for j, neg, terms in bl:
                q[j] = int(neg) ^ int(any(cl[t] for t in terms))
        assert all(q[where[c]] == table[k][c] for c in var), ents[k]
        assert sum(cl) == 6, (ents[k], sum(cl))         # 每份 rom 每次请求恰好一个入口（§3.3 第 6 条）

    os.makedirs(B, exist_ok=True)
    o = lambda terms, v: ' | '.join('%s[%d]' % (v, t) for t in terms) or "1'b0"
    L = ['// 由 gen_rom_v.py 从 assets/rom/rom.jkm.json 按模型层级生成，勿手改', '']
    L += ['// G2 拼音：467 根拼音入口线 → %d 根位置字符线' % len(sel), '(* keep_hierarchy *)',
          'module rom_pinyin (input wire [%d:0] l, output wire [%d:0] s);' % (N - 1, len(sel) - 1)]
    for i, (x, ls) in enumerate(zip(sel, sel_lines)):
        L.append('    assign s[%d] = %s;   // G1.G2.%s %s' % (i, o(ls, 'l'), x['id'], ' '.join(x['pro']['tag'])))
    L += ['endmodule', '', '// 级联点（G1 的直接成员）：位置字符线与单字符入口线取或', '(* keep_hierarchy *)',
          'module rom_call (input wire [%d:0] l, input wire [%d:0] s, output wire [%d:0] c);' % (N - 1, len(sel) - 1, len(calls) - 1)]
    for i, (x, (sa, la)) in enumerate(zip(calls, call_in)):
        L.append('    assign c[%d] = %s;   // G1.%s %s' % (i, ' | '.join(['s[%d]' % a for a in sa] + ['l[%d]' % b for b in la]), x['id'], ' '.join(x['pro']['tag'][1:])))
    L.append('endmodule')
    for i, (gid, up, val) in enumerate(copies, 1):
        bl = bits[gid]
        L += ['', '// %s（ASCII rom，位置 %d）：%d 个入口，存 %d 位' % (gid, i, len(up), len(bl)), '(* keep_hierarchy *)',
              'module rom_ascii%d (input wire [%d:0] c, output wire [%d:0] q);' % (i, len(calls) - 1, max(len(bl), 1) - 1)]
        for n, (j, neg, terms) in enumerate(bl):
            L.append("    assign q[%d] = %s(%s);   // 存储位 %d" % (n, '~' if neg else '', o(terms, 'c'), j))
        if not bl:
            L.append("    assign q[0] = 1'b0;")
        L.append('endmodule')
    L += ['', '// 源数据存储：级联点线打一拍，查表结果再打一拍（三层或门分在两拍里）', '(* keep_hierarchy *)',
          'module rom_src (input wire clk, input wire [%d:0] lines, output reg [%d:0] q = 0);' % (N - 1, NV - 1),
          '    wire [%d:0] s;' % (len(sel) - 1), '    wire [%d:0] cn;' % (len(calls) - 1), '    reg  [%d:0] c = 0;' % (len(calls) - 1),
          '    rom_pinyin u_pinyin (.l(lines), .s(s));', '    rom_call   u_call   (.l(lines), .s(s), .c(cn));',
          '    always @(posedge clk) c <= cn;']
    qn = []
    for i, (gid, _, _) in enumerate(copies, 1):
        bl = bits[gid]
        if bl:
            L.append('    wire [%d:0] q%d;' % (len(bl) - 1, i))
            L.append('    rom_ascii%d u_ascii%d (.c(c), .q(q%d));' % (i, i, i))
            qn += [(j, 'q%d[%d]' % (i, n)) for n, (j, _, _) in enumerate(bl)]
        else:
            L.append('    wire [0:0] q%d;   // 这一份没有非常量的存储位' % i)
            L.append('    rom_ascii%d u_ascii%d (.c(c), .q(q%d));' % (i, i, i))
    L.append('    always @(posedge clk) q <= {%s};' % ', '.join(n for _, n in sorted(qn, reverse=True)))
    L.append('endmodule')
    open(os.path.join(B, 'rom_src.v'), 'w').write('\n'.join(L) + '\n')
    with open(os.path.join(B, 'rom_params.vh'), 'w') as f:
        f.write('// 由 gen_rom_v.py 生成\nlocalparam N = %d, NV = %d;\n' % (N, NV))
    with open(os.path.join(B, 'rom_expand.vh'), 'w') as f:
        f.write('// 由 gen_rom_v.py 生成：data 第 c 列 → d[47-c]；常量列直接赋值，其余取 FIFO 读出的第 j 位\n')
        for c in range(len(data)):
            f.write('assign d[%d] = %s;\n' % (47 - c, "1'b%d" % const[c] if c in const else 'rdata[%d]' % where[c]))
    json.dump({'model': 'assets/rom/rom.jkm.json', 'entries': N, 'pos_chars': len(sel), 'calls': len(calls), 'stored': NV,
               'const_cols': const, 'stored_cols': [c for c, _ in store],
               'per_rom': {gid: {'entries': len(up), 'stored_bits': len(bits[gid]), 'inverted': sum(n for _, n, _ in bits[gid])} for gid, up, _ in copies},
               'or_inputs': {'pinyin': sum(map(len, sel_lines)), 'call': sum(len(a) + len(b) for a, b in call_in),
                             'ascii': sum(len(t) for bl in bits.values() for _, _, t in bl)},
               'rows': [{'entry': e, 'data': r} for e, r in zip(ents, table)]},
              open(os.path.join(B, 'rom_table.json'), 'w'), ensure_ascii=False)
    print('表：%d 行；data 48 列中常量 %d 列，非常量 %d 列，存 %d 位；位置字符 %d、级联点 %d；各 rom 存储位 %s；按生成的连线逐入口求值与表相同' %
          (N, len(const), len(var), NV, len(sel), len(calls), {g: len(b) for g, b in bits.items()}))


if __name__ == '__main__':
    main()
