#!/usr/bin/env python3
"""生成 assets/pinyin/pinyin.jkm.json：497 个同级独热入口的 rom 结构，与 ASCII.jkm.json 同一套做法。

用户 2026-11-29 指定：
  输入 = 490 个拼音前缀入口（a、zh、zhon、zhong……，见 syllables.py，含完整音节）＋ 7 个结束符入口（1—5、空格、'），
         全部同级，每次请求注入一个，结构不做判断、不记状态，整个写成 rom（JKRD8 §3.3）；
  输出 = data：这个入口所代表字符串的 ASCII 字节，串行输出；done：每次请求都为 1。
JKM 的 data 组列 6 个字节（48 位，最长前缀 6 个字母；JKM.output 是固定的成员列表），第 1 个字节在前，每字节高位在前，
不足 6 字节的在后面补 0x00；串行帧只发有效字节（末尾的 0x00 字节不发），再加 done 一位，帧长 9—49 位。
字符串都不含 0x00，所以“末尾去掉 0x00”恰好得到字符串本身；帧格式属于运行端（JKRD8 §11.3），不改模型。

结构（单根 G1，type rom）：
  Q1—Q497     输入入口，入口 k 的 pro.tag 记它代表的字符串；
  data 的每一位：各行都相同的位（每个字节的最高位恒为 0）用一个空 EX 节点，q 为这个常量；
                 其余各位用一对配对节点（零侧由该位为 0 的入口触发、一侧由该位为 1 的入口触发）加一个异或节点；
  开始标记与 done：done 的 trigger.all 等待开始标记与全部 48 个 data 节点，每次请求都到齐，done=1。
"""
import json, os
from syllables import syllables, prefixes

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
OUT = os.path.join(ROOT, 'assets', 'pinyin', 'pinyin.jkm.json')
TABLE = os.path.join(ROOT, 'assets', 'pinyin', 'entries.json')
NBYTES = 6
TERMS = ['1', '2', '3', '4', '5', ' ', "'"]


def strings():
    """入口顺序：490 个前缀（按长度、再按字母序），再接 7 个结束符"""
    return prefixes(syllables()) + TERMS


def encode(s):
    b = s.encode('ascii') + b'\x00' * (NBYTES - len(s))
    return [(b[i] >> (7 - j)) & 1 for i in range(NBYTES) for j in range(8)]   # 48 位，第 1 字节高位在前


def build():
    S = strings()
    rows = [encode(s) for s in S]
    members, n = [], [0]

    def nid():
        n[0] += 1
        return 'Q%d' % n[0]

    ent = []
    for s in S:
        q = nid()
        ent.append(q)
        members.append({'id': q, 'q': 1, 'trigger': {'any': []}, 'pro': {'tag': ['str', s]}})
    data = []
    for col in range(NBYTES * 8):
        vals = {r[col] for r in rows}
        tag = ['byte%d' % (col // 8), 'bit%d' % (7 - col % 8)]
        if len(vals) == 1:
            q = nid()
            members.append({'id': q, 'q': vals.pop(), 'trigger': {'any': ent}, 'pro': {'tag': tag + ['const']}})
            data.append(q)
            continue
        z, o = nid(), nid()
        zeros = [ent[k] for k, r in enumerate(rows) if r[col] == 0]
        ones = [ent[k] for k, r in enumerate(rows) if r[col] == 1]
        members.append({'id': z, 'q': 0, 'trigger': {'any': zeros}, 'sources': {'seed': 0, 's': [o], 'ex': ['K']}})
        members.append({'id': o, 'q': 0, 'trigger': {'any': ones}, 'sources': {'seed': 1, 's': [z], 'ex': ['K']}})
        x = nid()
        members.append({'id': x, 'q': 0, 'trigger': {'any': [z, o]}, 'sources': {'seed': 0, 's': [z, o], 'ex': ['K', 'K']}, 'pro': {'tag': tag}})
        data.append(x)
    start = nid()
    members.append({'id': start, 'q': 1, 'trigger': {'any': ent}, 'pro': {'tag': ['pre']}})
    done = nid()
    srcs = [start] + data
    members.append({'id': done, 'q': 1, 'trigger': {'all': srcs}, 'pro': {'tag': ['done']}, 'runtime': {'trigger_all': [None] * len(srcs)}})
    g = lambda q: 'G1.' + q
    m = {
        'jkm': 'PINYIN',
        'version': '8.0.0',
        'threads': ['main'],
        'input': {'G1.transaction_any': ent},
        'output': {'data': [g(q) for q in data], 'done': [g(done)]},
        'roots': [{'id': 'G1', 'thread': 'main', 'trigger': {'transaction_any': ent},
                   'pro': {'tag': ['PINYIN.prefix.ASCII']}, 'type': 'rom', 'members': members}],
    }
    return m, S, rows


def dump(m):
    d = lambda x: json.dumps(x, ensure_ascii=False)
    r = m['roots'][0]
    lines = ['{'] + ['  "%s": %s,' % (k, d(m[k])) for k in ('jkm', 'version', 'threads', 'input', 'output')]
    lines += ['  "roots": [', '    {'] + ['      "%s": %s,' % (k, d(r[k])) for k in ('id', 'thread', 'trigger', 'pro', 'type')]
    lines.append('      "members": [')
    ms = r['members']
    lines += ['        ' + d(x) + (',' if i < len(ms) - 1 else '') for i, x in enumerate(ms)]
    lines += ['      ]', '    }', '  ]', '}']
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    m, S, rows = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, 'w', encoding='utf-8').write(dump(m))
    json.dump({'note': '入口 Q(k+1) 代表 entries[k]；data 组为它的 ASCII 字节，6 字节后补 0x00；串行帧只发有效字节加 done', 'entries': S},
              open(TABLE, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    old = os.path.join(ROOT, 'assets', 'pinyin', 'syllables.json')
    if os.path.exists(old):
        os.remove(old)
    nconst = sum(1 for x in m['roots'][0]['members'] if 'const' in x.get('pro', {}).get('tag', []))
    print('写出 assets/pinyin/pinyin.jkm.json：%d 个 JKI；入口 %d 个（前缀 %d ＋ 结束符 %d）；data %d 位，其中常量位 %d' %
          (len(m['roots'][0]['members']), len(S), len(S) - len(TERMS), len(TERMS), NBYTES * 8, nconst))
