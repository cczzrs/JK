#!/usr/bin/env python3
"""按 JKRD8 第 9 节核对 assets/rom/rom.jkm.json（最外层 G1 包住拼音 G2 与 6 份 ASCII rom G3—G8，并行级联）。

1. 结构：595 个输入入口 = 128 个单字符 ＋ entries.json 中长度 ≥ 2 的 467 个拼音；JKM.input 与 G1 的登记一致；触发图无环；
   G3 与 ASCII.jkm.json 的根只差入口的 trigger 与 JKS 的 id、pro；§3.2：每个 JKS 的前置成员只由同级 JKS、上一级 JKS 的直接成员
   触发（根由 JKM 注入）；§3.3：rom 结构外的 JKI 只引用它的输出成员，成员只引用结构内（入口除外）；
2. 从初始状态依次注入 595 个入口：49 位 = 这个字符串的 ASCII 字节（6 字节，后补 0x00，期望值由 str.encode 独立算出）＋ done 1；
3. 表能推出（§3.3）：G3—G8 各自单独按普通 JKS 执行，逐对穷举配对节点的可达状态 × 全部入口，输出只取决于入口；
4. 2 万次随机请求，每次 49 位都等于期望值。
"""
import copy, json, os, random, sys
from gen_jkm import OUT, TABLE
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pinyin'))
from jkm_eval import JKM

ASCII = os.path.join(os.path.dirname(OUT), '..', 'ascii-bit-design', 'ASCII.jkm.json')


def expect(s):
    return ''.join('{:08b}'.format(b) for b in s.encode('ascii').ljust(6, b'\x00'))


def check_sources(root):
    """§3.2：前置成员的 trigger 只引用同级 JKS 与上一级 JKS 的直接成员；返回违规列表"""
    bad = []

    def direct(g, p):
        return {p + '.' + x['id'] for x in g['members'] if 'members' not in x}

    def walk(g, p, parent, sibs):
        ok = set()
        for sp, s in sibs:
            ok |= direct(s, sp)
        if parent:
            ok |= direct(parent[1], parent[0])
        regs = {q for v in g['trigger'].values() for q in v}
        for x in g['members']:
            if 'members' not in x and x['id'] in regs:
                for r in next(iter(x['trigger'].values())):
                    if (r if '.' in r else p + '.' + r) not in ok:
                        bad.append((p + '.' + x['id'], r))
        kids = [(p + '.' + x['id'], x) for x in g['members'] if 'members' in x]
        for kp, k in kids:
            walk(k, kp, (p, g), [(sp, s) for sp, s in kids if s is not k])

    walk(root, root['id'], None, [])
    return bad


def main():
    m = JKM(OUT)
    g1 = m.m['roots'][0]
    multi = [s for s in json.load(open(TABLE, encoding='utf-8'))['entries'] if len(s) >= 2]
    S = [chr(k) for k in range(128)] + multi
    ent = ['G1.' + q for q in m.m['input']['G1.transaction_any']]
    assert len(ent) == 595 == len(S) and sorted(m.entries) == sorted(ent) and g1['trigger'] == {'transaction_any': [p[3:] for p in ent]}
    for p, s in zip(ent, S):
        assert m.nodes[p]['pro']['tag'] == (['chr', '0x%02X' % ord(s)] if len(s) == 1 else ['str', s])
    subs = {x['id']: x for x in g1['members'] if 'members' in x}
    roms = [subs['G%d' % i] for i in range(3, 9)]
    assert all(g.get('type') == 'rom' for g in roms) and 'type' not in subs['G2']
    a = json.load(open(ASCII, encoding='utf-8'))['roots'][0]
    g3 = copy.deepcopy(subs['G3'])
    for x, y in zip(g3['members'], a['members']):
        if x['trigger'] != y['trigger']:
            assert y['trigger'] == {'any': []}, (x, y)
            x['trigger'] = y['trigger']
    assert g3['members'] == a['members'] and g3['trigger'] == a['trigger']
    bad = check_sources(g1)
    assert not bad, bad[:5]
    # §3.3 rom 的封闭：结构内成员只引用结构内（入口除外）；结构外只引用非入口成员（被外部引用的就是输出成员）
    for g in roms:
        pre = 'G1.%s.' % g['id']
        inside = {p for p in m.nodes if p.startswith(pre)}
        ents = {pre + q for q in g['trigger']['transaction_any']}
        for p in inside - ents:
            assert all(r in inside for r in m.trig[p][1] + m.src[p][1]), p
        outer = {r for p in m.nodes if p not in inside for r in m.trig[p][1] + m.src[p][1] if r in inside}
        assert len(outer) == 9 and not (outer & ents)
    print('结构：G1 直接成员 %d 个 JKI，子 JKS G2（普通）与 G3—G8（rom）；入口 595 = 单字符 128 ＋ 拼音多字母 467；触发图无环；'
          'G3 与 ASCII.jkm.json 的根只差入口的 trigger；§3.2 入口来源合规；rom 结构封闭，外部只引用 8 个数据位与 done'
          % sum('members' not in x for x in g1['members']))

    def run(k):
        m.request([ent[k]])
        o = m.outputs()
        got = ''.join(map(str, o['data']))
        assert got == expect(S[k]) and o['done'] == [1], (S[k], got)

    for k in range(len(S)):
        run(k)
    print('从初始状态依次注入 595 个入口：49 位都等于字符串的 ASCII 字节（后补 0x00）＋ done 1，例如 zhong → 7A 68 6F 6E 67 00、A → 41 00 00 00 00 00')

    # 表能推出：每份 ASCII rom 单独成模型（入口改为输入入口），逐对穷举
    total = 0
    for g in roms:
        r = copy.deepcopy(g)
        r['id'] = 'G1'
        for x in r['members']:
            if x['id'] in r['trigger']['transaction_any']:
                x['trigger'] = {'any': []}
        sub = JKM({'jkm': 'T', 'version': '8.0.0', 'threads': ['main'], 'input': {'G1.transaction_any': r['trigger']['transaction_any']},
                   'output': {}, 'roots': [r]})
        es = ['G1.' + q for q in r['trigger']['transaction_any']]
        code = {p: int(sub.nodes[p]['pro']['tag'][1], 16) for p in es}
        bitn = {x['id']: int(x['pro']['tag'][0][1]) for x in r['members'] if x.get('pro', {}).get('tag', [''])[0][:1] == 'B'}
        for x in r['members']:
            if 'const' in x.get('pro', {}).get('tag', []):
                assert all((c >> bitn[x['id']]) & 1 == x['q'] for c in code.values())
        xs = {tuple(x['sources']['s']): x['id'] for x in r['members'] if len(x.get('sources', {}).get('s', [])) == 2}
        for (z, o), x in xs.items():
            zp, op, xp = 'G1.' + z, 'G1.' + o, 'G1.' + x
            seen, todo = set(), [(0, 0)]
            while todo:
                st = todo.pop()
                if st in seen:
                    continue
                seen.add(st)
                for e in es:
                    sub.reset()
                    sub.q[zp], sub.q[op] = st
                    sub.request([e])
                    assert sub.q[xp] == (code[e] >> bitn[x]) & 1
                    todo.append((sub.q[zp], sub.q[op]))
                    total += 1
            assert seen == {(0, 0), (0, 1), (1, 1), (1, 0)}
    print('表能推出（§3.3）：G3—G8 的配对节点各有 4 个可达状态，%d 次逐对穷举中输出位都只取决于入口；常量列与各行一致' % total)

    m.reset()
    rnd = random.Random(7)
    for _ in range(20000):
        run(rnd.randrange(len(S)))
    print('2 万次随机请求：每次 49 位都等于期望值')
    print('全部通过')


if __name__ == '__main__':
    main()
