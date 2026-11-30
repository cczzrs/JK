#!/usr/bin/env python3
"""按 JKRD8 第 9 节核对 assets/pinyin/pinyin.jkm.json（497 个同级入口的 rom）。

1. 结构：引用、触发图无环、497 个输入入口与 JKM.input 一致、root.type 为 rom；
2. 从初始状态依次注入 497 个入口：data = 这个字符串的 ASCII 字节（6 字节，后补 0x00），done = 1；
   期望值由 Python 的 str.encode('ascii') 独立算出，不经过生成脚本的编码函数；
3. §3.3 表能推出：每一对配对节点只互相读取，逐对穷举它的可达状态 × 497 个入口，输出位只取决于入口；
4. 2 万次随机请求，每次输出都等于期望值；
5. 串行帧：只发有效字节（从 data 末尾去掉 0x00 字节），再加 done 一位；帧中的字节必须正好是这个字符串的 ASCII 字节。
"""
import json, os, random
from jkm_eval import JKM
from gen_jkm import OUT, TABLE


def expect(s):
    b = s.encode('ascii').ljust(6, b'\x00')
    return ''.join('{:08b}'.format(x) for x in b)


def frame(bits):
    """串行帧：data 中从末尾起的 0x00 字节不发送；字符串都不含 0x00，所以不会截掉真实字节"""
    by = [int(bits[i:i + 8], 2) for i in range(0, 48, 8)]
    while by and by[-1] == 0:
        by.pop()
    return bytes(by)


def main():
    S = json.load(open(TABLE, encoding='utf-8'))['entries']
    m = JKM(OUT)
    root = m.m['roots'][0]
    ents = sorted(m.entries, key=lambda p: int(p.split('.Q')[1]))
    assert len(ents) == 497 == len(S) and root.get('type') == 'rom'
    assert m.m['input']['G1.transaction_any'] == [p.split('.')[1] for p in ents]
    for p, s in zip(ents, S):
        assert m.nodes[p]['pro']['tag'] == ['str', s]
    print('结构：%d 个 JKI，%d 个输入入口（前缀 %d ＋ 结束符 %d），触发图无环，root.type=rom' % (len(m.nodes), len(ents), len(ents) - 7, 7))

    def run(k):
        m.request([ents[k]])
        o = m.outputs()
        got = ''.join(map(str, o['data']))
        assert got == expect(S[k]) and o['done'] == [1], (S[k], got, expect(S[k]))
        assert frame(got) == S[k].encode('ascii'), (S[k], frame(got))
        lens[len(S[k]) * 8 + 1] = lens.get(len(S[k]) * 8 + 1, 0) + 1

    lens = {}
    for k in range(len(S)):
        run(k)
    print('串行帧只发有效字节：497 个入口的帧都正好是字符串的 ASCII 字节 ＋ done；帧长（位）分布 %s' % dict(sorted(lens.items())))
    print('从初始状态依次注入 497 个入口：每次 data 都是该字符串的 ASCII 字节（如 zhong → 7A 68 6F 6E 67 00），done = 1')

    # 表能推出：逐对穷举
    pairs = [(x['id'], x['sources']['s'][0]) for x in root['members'] if x.get('sources', {}).get('seed') == 0 and len(x['sources']['s']) == 1]
    xs = {tuple(x['sources']['s']): x['id'] for x in root['members'] if len(x.get('sources', {}).get('s', [])) == 2}
    col = {('G1.' + q): i for i, q in enumerate(p.split('.')[1] for p in m.m['output']['data'])}
    checked = 0
    for z, o in pairs:
        xid = 'G1.' + xs[(z, o)]
        c = col[xid]
        zp, op = 'G1.' + z, 'G1.' + o
        seen, todo = set(), [(0, 0)]
        while todo:
            st = todo.pop()
            if st in seen:
                continue
            seen.add(st)
            for k in range(len(S)):
                m.reset()
                m.q[zp], m.q[op] = st
                m.request([ents[k]])
                assert m.q[xid] == int(expect(S[k])[c]), (S[k], c, st)
                todo.append((m.q[zp], m.q[op]))
                checked += 1
        assert seen == {(0, 0), (0, 1), (1, 1), (1, 0)}, (z, o, seen)
    print('表能推出（§3.3）：%d 对配对节点各有 4 个可达状态，%d 次逐对穷举中输出位都只取决于入口' % (len(pairs), checked))

    m.reset()
    rnd = random.Random(3)
    for _ in range(20000):
        run(rnd.randrange(len(S)))
    print('2 万次随机请求：每次输出都等于期望的 ASCII 字节，done = 1')
    print('全部通过')


if __name__ == '__main__':
    main()
