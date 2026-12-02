#!/usr/bin/env python3
"""生成 assets/rom/rom.jkm.json：ASCII 与拼音合并成一个 JKM，最外层包成一个根 JKS，并行级联（用户 2026-11-30 指定）。

根 G1（最外层，普通 JKS）的直接成员与子 JKS：
  输入入口  595 个，JKM 注入，trigger.any 为 []：先是 128 个单字符（ASCII 码 k → G1.Q(k+1)），再是 467 个拼音多字母
            （entries.json 中长度 ≥ 2 的前缀，顺序不变，G1.Q129—G1.Q595）。
  G2        拼音（子 JKS，普通 JKS）：入口 = 467 个多字母，由 G1 的对应输入入口触发；每个位置 i（1—6）与字符 c 一个节点 (i, c)，
            由“第 i 个字符是 c”的入口触发（不足 6 个字符的位置 c = 0x00）。G2 不写 rom：rom 的输出成员每次请求都通知（§3.3），
            表达不了“只调用选中的字符”。
  G3—G8     6 份 ASCII（子 JKS，type rom），G(2+i) 对应位置 i。只保留位置 i 会调用的字符作入口（子 JKS 的入口不能是 []，§2.2）：
            G3 照抄 assets/ascii-bit-design/ASCII.jkm.json 的根（全部 128 个入口），只把入口的 trigger 换成级联点；
            G4—G8 是这个位置的字母加 0x00，每一列（B7…B0）各行相同的用常量节点，否则用一对配对节点加一个异或节点，开始标记与 done 同 ASCII。
  级联点    (i, c)：G1 的直接成员，由 G2 的 (i, c) 与单字符入口触发（单字符 c：位置 1 调用 c，位置 2—6 调用 0x00），
            触发 G(2+i) 中字符 c 的入口（上一级的直接成员，§3.2）。
  输出      data 48 位：第 i 字节的每一位读 G(2+i) 的对应位；done：trigger.all 等 G3—G8 的 6 个 done。JKM.output 共 49 位。
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
TABLE = os.path.join(ROOT, 'assets', 'pinyin', 'entries.json')
ASCII = os.path.join(ROOT, 'assets', 'ascii-bit-design', 'ASCII.jkm.json')
OUT = os.path.join(ROOT, 'assets', 'rom', 'rom.jkm.json')
POS = 6


def strings():
    """595 个输入入口代表的字符串：128 个单字符，再接拼音多字母"""
    multi = [s for s in json.load(open(TABLE, encoding='utf-8'))['entries'] if len(s) >= 2]
    return [chr(k) for k in range(128)] + multi


def at(s, i):
    """字符串 s 第 i 个位置（从 1 起）调用的 ASCII 码；不足时为 0x00"""
    return ord(s[i - 1]) if i <= len(s) else 0


class Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return 'Q%d' % self.n


def ascii_rom(gid, pos, codes, up):
    """一份 ASCII rom：入口是 codes 中的字符，入口 c 由 up(c) 触发；返回 (JKS, [B7…B0 节点 id], done id)"""
    nid, m = Ids(), []
    ent = {}
    for c in codes:
        q = nid()
        ent[c] = q
        m.append({'id': q, 'q': 1, 'trigger': {'any': up(c)}, 'pro': {'tag': ['pre', '0x%02X' % c]}})
    order = [ent[c] for c in codes]
    bits = []
    for j in range(7, -1, -1):
        vals = {(c >> j) & 1 for c in codes}
        if len(vals) == 1:
            q = nid()
            m.append({'id': q, 'q': vals.pop(), 'trigger': {'any': order}, 'pro': {'tag': ['B%d' % j, 'const']}})
            bits.append(q)
            continue
        z, o, x = nid(), nid(), nid()
        m.append({'id': z, 'q': 0, 'trigger': {'any': [ent[c] for c in codes if not (c >> j) & 1]}, 'sources': {'seed': 0, 's': [o], 'ex': ['K']}})
        m.append({'id': o, 'q': 0, 'trigger': {'any': [ent[c] for c in codes if (c >> j) & 1]}, 'sources': {'seed': 1, 's': [z], 'ex': ['K']}})
        m.append({'id': x, 'q': 0, 'trigger': {'any': [z, o]}, 'sources': {'seed': 0, 's': [z, o], 'ex': ['K', 'K']}, 'pro': {'tag': ['B%d' % j]}})
        bits.append(x)
    start, done = nid(), nid()
    m.append({'id': start, 'q': 1, 'trigger': {'any': order}, 'pro': {'tag': ['pre']}})
    srcs = [start] + bits
    m.append({'id': done, 'q': 1, 'trigger': {'all': srcs}, 'pro': {'tag': ['done']}, 'runtime': {'trigger_all': [None] * len(srcs)}})
    g = {'id': gid, 'thread': 'main', 'trigger': {'transaction_any': order}, 'pro': {'tag': ['ASCII.pos%d' % pos]}, 'type': 'rom', 'members': m}
    return g, bits, done


def ascii_full(up):
    """G3：照抄 ASCII.jkm.json 的根，入口 Q(c+1) 改由 up(c) 触发"""
    a = json.load(open(ASCII, encoding='utf-8'))
    g = a['roots'][0]
    for x in g['members']:
        if x['trigger'] == {'any': []}:
            x['trigger'] = {'any': up(int(x['id'][1:]) - 1)}
    g.update({'id': 'G3', 'pro': {'tag': ['ASCII.pos1']}})
    bits = [p.split('.')[1] for p in a['output']['data']]
    return g, bits, a['output']['done'][0].split('.')[1]


def model():
    S = strings()
    single, multi = S[:128], S[128:]
    nid = Ids()
    ent = [nid() for _ in S]                                   # G1.Q1—G1.Q595
    entries = [{'id': q, 'q': 1, 'trigger': {'any': []}, 'pro': {'tag': ['chr', '0x%02X' % ord(s)] if len(s) == 1 else ['str', s]}}
               for q, s in zip(ent, S)]
    # G2 拼音
    pid, pm, pent = Ids(), [], []
    for k, s in enumerate(multi):
        q = pid()
        pent.append(q)
        pm.append({'id': q, 'q': 1, 'trigger': {'any': ['G1.' + ent[128 + k]]}, 'pro': {'tag': ['str', s]}})
    sel = {}                                                   # (i, c) → G2 节点 id
    for i in range(1, POS + 1):
        for c in sorted({at(s, i) for s in multi}):
            q = pid()
            sel[(i, c)] = q
            pm.append({'id': q, 'q': 1, 'trigger': {'any': [pent[k] for k, s in enumerate(multi) if at(s, i) == c]},
                       'pro': {'tag': ['pos%d' % i, '0x%02X' % c]}})
    g2 = {'id': 'G2', 'thread': 'main', 'trigger': {'transaction_any': pent}, 'pro': {'tag': ['PINYIN.multi']}, 'members': pm}
    # 每个位置会调用的字符；级联点 id 先分配（ASCII 副本的入口要引用它们）
    codes = {i: sorted({at(s, i) for s in S}) for i in range(1, POS + 1)}
    call = {(i, c): nid() for i in range(1, POS + 1) for c in codes[i]}
    up = lambda i: (lambda c: ['G1.' + call[(i, c)]])
    assert codes[1] == list(range(128))
    copies = [ascii_full(up(1))] + [ascii_rom('G%d' % (i + 2), i, codes[i], up(i)) for i in range(2, POS + 1)]
    calls = []
    for (i, c), q in call.items():
        up = (['G1.G2.' + sel[(i, c)]] if (i, c) in sel else []) + ['G1.' + ent[k] for k, s in enumerate(single) if at(s, i) == c]
        calls.append({'id': q, 'q': 1, 'trigger': {'any': up}, 'pro': {'tag': ['call', 'pos%d' % i, '0x%02X' % c]}})
    data, outs = [], []
    for i, (g, bits, _) in enumerate(copies, 1):
        for j, b in zip(range(7, -1, -1), bits):
            q = nid()
            src = 'G1.%s.%s' % (g['id'], b)
            outs.append({'id': q, 'q': 0, 'trigger': {'any': [src]}, 'sources': {'seed': 0, 's': [src], 'ex': ['K']},
                         'pro': {'tag': ['byte%d' % i, 'B%d' % j]}})
            data.append(q)
    dsrc = ['G1.%s.%s' % (g['id'], d) for g, _, d in copies]
    done = nid()
    outs.append({'id': done, 'q': 1, 'trigger': {'all': dsrc}, 'pro': {'tag': ['done']}, 'runtime': {'trigger_all': [None] * len(dsrc)}})
    g1 = {'id': 'G1', 'thread': 'main', 'trigger': {'transaction_any': ent}, 'pro': {'tag': ['ROM.ASCII.PINYIN']},
          'members': entries + [g2] + [c[0] for c in copies] + calls + outs}
    m = {
        'jkm': 'ROM',
        'version': '8.0.0',
        'threads': ['main'],
        'input': {'G1.transaction_any': ent},
        'output': {'data': ['G1.' + q for q in data], 'done': ['G1.' + done]},
        'roots': [g1],
    }
    return m, S, codes


def dump(m):
    """排版：JKM 与 JKS 逐键换行，每个 JKI 一行"""
    d = lambda x: json.dumps(x, ensure_ascii=False)
    lines = ['{'] + ['  "%s": %s,' % (k, d(m[k])) for k in ('jkm', 'version', 'threads', 'input', 'output')]

    def jks(g, ind, last):
        p = ' ' * ind
        lines.append(p + '{')
        lines.extend(p + '  "%s": %s,' % (k, d(g[k])) for k in ('id', 'thread', 'trigger', 'pro', 'type') if k in g)
        lines.append(p + '  "members": [')
        for i, x in enumerate(g['members']):
            end = i == len(g['members']) - 1
            if 'members' in x:
                jks(x, ind + 4, end)
            else:
                lines.append(p + '    ' + d(x) + ('' if end else ','))
        lines.append(p + '  ]')
        lines.append(p + '}' + ('' if last else ','))

    lines.append('  "roots": [')
    for i, r in enumerate(m['roots']):
        jks(r, 4, i == len(m['roots']) - 1)
    lines += ['  ]', '}']
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    m, S, codes = model()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, 'w', encoding='utf-8').write(dump(m))
    json.loads(open(OUT, encoding='utf-8').read())
    g1 = m['roots'][0]
    direct = [x for x in g1['members'] if 'members' not in x]
    print('写出 assets/rom/rom.jkm.json：G1 直接成员 %d 个 JKI（入口 595、级联点 %d、输出 49）' %
          (len(direct), sum(len(v) for v in codes.values())))
    for g in (x for x in g1['members'] if 'members' in x):
        print('  %s %s：%d 个 JKI，入口 %d 个' % (g['id'], g.get('type', '普通'), len(g['members']), len(g['trigger']['transaction_any'])))
