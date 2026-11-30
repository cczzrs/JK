#!/usr/bin/env python3
"""JKRD8 第 9 节（请求求值）的通用求值程序，供核对 JKM 用。

支持：多个根 JKS；JKS 登记 any、transaction_any（不整合）与 all、transaction（按轮整合，§4.2）；
JKI 的 any 与 all（到达记录在请求之间保留）；EX 的 J、K 与 seed；publish 的七种模式；
输入入口的独热注入与数据入口注入；读值规则：来源是祖先读新值，否则读请求开始时的值（§5.1）。
不支持 rom 结构的查表执行（§3.3）：type 为 rom 的结构在这里按普通结构求值，这正是推出表的方法。
"""
import json


def _members(jks, path, out, owner):
    for m in jks['members']:
        p = path + '.' + m['id']
        if 'members' in m:
            _members(m, p, out, owner)
        else:
            out[p] = m
            owner[p] = (path, jks)


class JKM:
    def __init__(self, path_or_obj):
        self.m = json.load(open(path_or_obj, encoding='utf-8')) if isinstance(path_or_obj, str) else path_or_obj
        assert self.m['version'] == '8.0.0'
        self.nodes, self.owner = {}, {}
        for r in self.m['roots']:
            _members(r, r['id'], self.nodes, self.owner)
        self.resolve = lambda scope, ref: ref if '.' in ref else scope + '.' + ref
        # 每个节点的 trigger 来源、sources、整合
        self.trig, self.src = {}, {}
        for p, x in self.nodes.items():
            scope = self.owner[p][0]
            t = x['trigger']
            kind = 'any' if 'any' in t else 'all'
            self.trig[p] = (kind, [self.resolve(scope, r) for r in t[kind]])
            s = x.get('sources', {})
            self.src[p] = (s.get('seed'), [self.resolve(scope, r) for r in s.get('s', [])], s.get('ex', []))
        # JKS 的 all／transaction 整合：前置 → 该登记；受整合订阅者
        self.regs = []      # (jks 路径, 类型, [前置路径])
        def walk(jks, path):
            for typ, preds in jks['trigger'].items():
                self.regs.append((path, typ, [path + '.' + q for q in preds]))
            for m in jks['members']:
                if 'members' in m:
                    walk(m, path + '.' + m['id'])
        for r in self.m['roots']:
            walk(r, r['id'])
        self.integrated = {}   # (前置, 订阅者) → 登记序号
        for ri, (gpath, typ, preds) in enumerate(self.regs):
            if typ not in ('all', 'transaction'):
                continue
            members = {p for p in self.nodes if p.startswith(gpath + '.')}
            for P in preds:
                for S in members:
                    if S in preds:
                        continue
                    if P in self.trig[S][1]:
                        self.integrated[(P, S)] = ri
        self.entries = [p for p, x in self.nodes.items() if x['trigger'].get('any') == [] ]
        self._graph()
        self.reset()

    def _graph(self):
        succ = {p: set() for p in self.nodes}
        for S, (kind, srcs) in self.trig.items():
            for P in srcs:
                assert P in self.nodes, '%s 引用了不存在的 %s' % (S, P)
                if (P, S) in self.integrated:
                    for Q in self.regs[self.integrated[(P, S)]][2]:
                        succ[Q].add(S)
                else:
                    succ[P].add(S)
        for p, (seed, srcs, ex) in self.src.items():
            for s in srcs:
                assert s in self.nodes, '%s 的 sources 引用了不存在的 %s' % (p, s)
            if ex:
                assert len(ex) == len(srcs)
        order, state = [], {}
        import sys
        sys.setrecursionlimit(100000)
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
        for p in self.nodes:
            visit(p)
        order.reverse()
        self.order = order
        anc = {p: set() for p in self.nodes}
        for u in order:
            for v in succ[u]:
                anc[v] |= anc[u] | {u}
        self.anc = anc
        self.longest_ex = max(len(v[2]) for v in self.src.values())

    def reset(self):
        self.q = {p: x['q'] for p, x in self.nodes.items()}
        self.rec = {p: [None] * len(self.trig[p][1]) for p in self.nodes if self.trig[p][0] == 'all'}
        self.round = {ri: set() for ri, r in enumerate(self.regs) if r[1] in ('all', 'transaction')}

    def request(self, inject):
        """inject：输入入口路径的列表（独热），或 {路径: 值}（数据入口）"""
        if isinstance(inject, dict):
            for p, v in inject.items():
                self.q[p] = v
            inject = list(inject)
        for p in inject:
            assert p in self.entries, p
        start = dict(self.q)
        notified = set(inject)
        released = {}       # 登记序号 → 本次是否到齐放行
        new = {}
        for p in self.order:
            if p in inject or p in self.entries:
                continue
            kind, srcs = self.trig[p]
            arrived = []
            for P in srcs:
                if (P, p) in self.integrated:
                    ri = self.integrated[(P, p)]
                    if ri not in released:
                        preds = self.regs[ri][2]
                        got = self.round[ri] | {Q for Q in preds if Q in notified}
                        if got >= set(preds):
                            released[ri] = True
                            self.round[ri] = set()
                        else:
                            released[ri] = False
                            self.round[ri] = got
                    arrived.append(released[ri])
                else:
                    arrived.append(P in notified)
            if kind == 'any':
                trig = any(arrived)
            else:
                r = self.rec[p]
                for k, a in enumerate(arrived):
                    if a:
                        r[k] = 1
                trig = all(v == 1 for v in r)
                if trig:
                    self.rec[p] = [None] * len(r)
            if not trig:
                continue
            seed, ss, ex = self.src[p]
            qb = start[p]
            if ex:
                acc = seed if seed is not None else qb
                for s, op in zip(ss, ex):
                    v = new.get(s, start[s]) if s in self.anc[p] else start[s]
                    acc = (acc ^ v) if op == 'K' else (acc & v)
                res = acc
                new[p] = res
                self.q[p] = res
            else:
                res = None
            pub = self.nodes[p].get('publish') or {'always': [0, 1]}
            mode = next(iter(pub))
            if res is None:
                ok = {'always': True, 'zero': qb == 0, 'one': qb == 1}.get(mode, False)
            else:
                ok = {'always': True, 'zero': res == 0, 'one': res == 1, 'never': False,
                      'always_changed': res != qb, 'zero_changed': qb == 1 and res == 0,
                      'one_changed': qb == 0 and res == 1}[mode]
            if ok:
                notified.add(p)
        # 本次没有订阅者的 all／transaction 登记也记入轮
        for ri in self.round:
            if ri not in released:
                preds = self.regs[ri][2]
                got = self.round[ri] | {Q for Q in preds if Q in notified}
                self.round[ri] = set() if got >= set(preds) else got
        return notified

    def outputs(self):
        return {g: [self.q[p] for p in grp] for g, grp in self.m['output'].items()}
