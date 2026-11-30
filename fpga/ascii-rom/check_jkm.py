#!/usr/bin/env python3
"""按 JKRD8 第 9 节（请求求值）核对 ASCII.jkm.json。

只实现这个模型用到的规则：单根 JKS、transaction_any（与 any 相同，第 7 节）、JKI 的 any 与 all、EX 的 K（异或）与 J（与）、
seed、默认 publish（always）。检查：
1. 引用都能解析、触发图无环（§8.1）、输入入口都在 JKM.input 中、output 成员存在；
2. 从初始状态逐个注入 128 个入口，每次的最终输出值 data = ASCII 码、done = 1；
3. §3.3“表能推出”：输出只取决于这一次是哪个入口。这个模型的第 j 对配对节点只互相读取，状态按位独立，
   所以对每一位穷举这一对的全部可达状态（从 (0,0) 出发）× 128 个入口；另跑 2 万次随机请求序列做旁证。
"""
import json, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, '..', '..', 'assets', 'ascii-bit-design', 'ASCII.jkm.json')


def load(path):
    m = json.load(open(path, encoding='utf-8'))
    assert m['version'] == '8.0.0'
    root = m['roots'][0]
    nodes = {x['id']: x for x in root['members']}
    assert len(nodes) == len(root['members']), '同层 id 重复'
    return m, root, nodes


def check_struct(m, root, nodes):
    entries = [i for i, x in nodes.items() if x['trigger'].get('any') == []]
    assert sorted(m['input']['G1.transaction_any'], key=lambda s: int(s[1:])) == sorted(entries, key=lambda s: int(s[1:]))
    assert root['trigger']['transaction_any'] == m['input']['G1.transaction_any']
    for i, x in nodes.items():
        refs = x['trigger'].get('any', []) + x['trigger'].get('all', []) + x.get('sources', {}).get('s', [])
        for r in refs:
            assert r in nodes, '%s 引用了不存在的 %s' % (i, r)
        if x.get('sources', {}).get('ex'):
            assert len(x['sources']['ex']) == len(x['sources']['s'])
    for grp in m['output'].values():
        for p in grp:
            assert p.split('.')[1] in nodes
    # 触发图：来源 → 订阅者；transaction_any 不整合，没有额外的边
    succ = {i: [] for i in nodes}
    for i, x in nodes.items():
        for r in x['trigger'].get('any', []) + x['trigger'].get('all', []):
            succ[r].append(i)
    order, state = [], {}

    def visit(u):
        if state.get(u) == 1:
            raise AssertionError('触发连接成环，经过 ' + u)
        if state.get(u) == 2:
            return
        state[u] = 1
        for v in succ[u]:
            visit(v)
        state[u] = 2
        order.append(u)
    for i in nodes:
        visit(i)
    order.reverse()
    anc = {i: set() for i in nodes}
    for u in order:
        for v in succ[u]:
            anc[v] |= anc[u] | {u}
    return order, anc, entries


class Model:
    def __init__(self, nodes, order, anc):
        self.nodes, self.order, self.anc = nodes, order, anc
        self.q = {i: x['q'] for i, x in nodes.items()}
        self.rec = {i: [None] * len(x['trigger']['all']) for i, x in nodes.items() if 'all' in x['trigger']}

    def request(self, inject):
        start = dict(self.q)
        notified = set(inject)
        new = {}
        for i in self.order:
            x = self.nodes[i]
            if i in inject:
                continue
            t = x['trigger']
            if 'any' in t:
                trig = any(s in notified for s in t['any'])
            else:
                r = self.rec[i]
                for k, s in enumerate(t['all']):
                    if s in notified:
                        r[k] = 1
                trig = all(v == 1 for v in r)
                if trig:
                    self.rec[i] = [None] * len(r)
            if not trig:
                continue
            src = x.get('sources', {})
            if src.get('ex'):
                acc = src['seed'] if 'seed' in src else start[i]
                for s, op in zip(src['s'], src['ex']):
                    v = new.get(s, start[s]) if s in self.anc[i] else start[s]
                    acc = acc ^ v if op == 'K' else acc & v
                new[i] = acc
                self.q[i] = acc
            notified.add(i)       # publish 省略即 always：每次触发都通知
        return notified


def outputs(m, model):
    return {g: [model.q[p.split('.')[1]] for p in grp] for g, grp in m['output'].items()}


def code_of(bits):
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def main():
    m, root, nodes = load(PATH)
    order, anc, entries = check_struct(m, root, nodes)
    entries.sort(key=lambda s: int(s[1:]))
    print('结构：%d 个 JKI，%d 个输入入口，触发图无环，root.type=%s' % (len(nodes), len(entries), root.get('type')))

    md = Model(nodes, order, anc)
    for k, e in enumerate(entries):
        md.request([e])
        o = outputs(m, md)
        assert code_of(o['data']) == k and o['done'] == [1], ('入口', e, o)
    print('从初始状态依次注入 128 个入口：每次 data = ASCII 码 0x00—0x7F，done = 1')

    # §3.3：逐位穷举配对状态
    pairs = [(x['id'], x['sources']['s'][0]) for x in root['members'] if x.get('sources', {}).get('seed') == 0 and len(x['sources']['s']) == 1]
    checked = 0
    for z, o in pairs:
        seen, todo = set(), [(0, 0)]
        while todo:
            st = todo.pop()
            if st in seen:
                continue
            seen.add(st)
            for e in entries:
                md = Model(nodes, order, anc)
                md.q[z], md.q[o] = st
                md.request([e])
                todo.append((md.q[z], md.q[o]))
                checked += 1
        assert seen == {(0, 0), (0, 1), (1, 1), (1, 0)}, seen
    # 每一位、每个可达配对状态、每个入口，输出位都等于该入口编码的那一位
    for idx, (z, o) in enumerate(pairs):
        j = 6 - idx
        outnode = [x['id'] for x in root['members'] if x.get('sources', {}).get('s') == [z, o]][0]
        for st in [(0, 0), (0, 1), (1, 1), (1, 0)]:
            for k, e in enumerate(entries):
                md = Model(nodes, order, anc)
                md.q[z], md.q[o] = st
                md.request([e])
                assert md.q[outnode] == (k >> j) & 1
    print('表能推出（§3.3）：7 对配对节点各有 4 个可达状态，%d 次逐位穷举中输出位都只取决于入口' % (checked + 7 * 4 * 128))

    rnd = random.Random(1)
    md = Model(nodes, order, anc)
    for n in range(20000):
        k = rnd.randrange(128)
        md.request([entries[k]])
        o = outputs(m, md)
        assert code_of(o['data']) == k and o['done'] == [1]
    print('2 万次随机请求：每次最终输出值都等于请求的 ASCII 码')
    print('全部通过')


if __name__ == '__main__':
    main()
