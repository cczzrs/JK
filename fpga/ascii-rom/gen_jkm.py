#!/usr/bin/env python3
"""生成 assets/ascii-bit-design/ASCII.jkm.json：7 位 ASCII 全表（0x00—0x7F）的 JKM，结构沿用十选一（§13.7）的配对节点技巧。

输入入口 Q1—Q128：注入 Q(k+1) 表示请求 ASCII 码 k。
  Q129       B7。空 EX，q 恒为 0；任一入口到达都通知一次。
  Q130—Q143  七对配对节点，依次对应 B6…B0：每对中“零侧”由该位为 0 的入口触发，seed 0、读对方，结果与对方相等；
             “一侧”由该位为 1 的入口触发，seed 1、读对方，结果与对方相反。两者的 sources 互相引用，但触发连接不成环（§8.1）。
  Q144       请求开始标记，空 EX，q=1。
  Q145—Q151  B6…B0。由对应的一对触发，读两者（都是祖先，读新值，§5.1）取异或。
  Q152       完成节点（done），trigger.all 等待 Q144、B7 与七个数据位。
根 JKS G1 写 "type": "rom"（§3.3）：统筹端按表执行，运行端按 fpga/ascii-rom/top.v 的或门查表实现。
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', '..', 'assets', 'ascii-bit-design', 'ASCII.jkm.json')
N = 128
ENTRY = ['Q%d' % (k + 1) for k in range(N)]
B7 = 'Q129'
PAIR = {j: ('Q%d' % (130 + 2 * (6 - j)), 'Q%d' % (131 + 2 * (6 - j))) for j in range(7)}   # bit j: (零侧, 一侧)
START = 'Q144'
OUTB = {j: 'Q%d' % (145 + (6 - j)) for j in range(7)}   # B6 → Q145 … B0 → Q151
DONE = 'Q152'


def members():
    m = []
    for k in range(N):
        m.append({'id': ENTRY[k], 'q': 1, 'trigger': {'any': []}, 'pro': {'tag': ['pre', '0x%02X' % k]}})
    m.append({'id': B7, 'q': 0, 'trigger': {'any': ENTRY}, 'pro': {'tag': ['B7']}})
    for j in range(6, -1, -1):
        z, o = PAIR[j]
        zeros = [ENTRY[k] for k in range(N) if not (k >> j) & 1]
        ones = [ENTRY[k] for k in range(N) if (k >> j) & 1]
        m.append({'id': z, 'q': 0, 'trigger': {'any': zeros}, 'sources': {'seed': 0, 's': [o], 'ex': ['K']}})
        m.append({'id': o, 'q': 0, 'trigger': {'any': ones}, 'sources': {'seed': 1, 's': [z], 'ex': ['K']}})
    m.append({'id': START, 'q': 1, 'trigger': {'any': ENTRY}, 'pro': {'tag': ['pre']}})
    for j in range(6, -1, -1):
        z, o = PAIR[j]
        m.append({'id': OUTB[j], 'q': 0, 'trigger': {'any': [z, o]}, 'sources': {'seed': 0, 's': [z, o], 'ex': ['K', 'K']},
                  'pro': {'tag': ['B%d' % j]}})
    srcs = [START, B7] + [OUTB[j] for j in range(6, -1, -1)]
    m.append({'id': DONE, 'q': 1, 'trigger': {'all': srcs}, 'pro': {'tag': ['done']}, 'runtime': {'trigger_all': [None] * len(srcs)}})
    return m


def model():
    return {
        'jkm': 'ASCII',
        'version': '8.0.0',
        'threads': ['main'],
        'input': {'G1.transaction_any': ENTRY},
        'output': {'data': ['G1.' + B7] + ['G1.' + OUTB[j] for j in range(6, -1, -1)], 'done': ['G1.' + DONE]},
        'roots': [{
            'id': 'G1',
            'thread': 'main',
            'trigger': {'transaction_any': ENTRY},
            'pro': {'tag': ['ASCII.bit.ALL']},
            'type': 'rom',
            'members': members(),
        }],
    }


def dump(m):
    """与 digits.jkm.json 相同的排版：JKM 与 JKS 逐键换行，每个 JKI 一行"""
    d = lambda x: json.dumps(x, ensure_ascii=False)
    r = m['roots'][0]
    lines = ['{',
             '  "jkm": %s,' % d(m['jkm']),
             '  "version": %s,' % d(m['version']),
             '  "threads": %s,' % d(m['threads']),
             '  "input": %s,' % d(m['input']),
             '  "output": %s,' % d(m['output']),
             '  "roots": [', '    {',
             '      "id": %s,' % d(r['id']),
             '      "thread": %s,' % d(r['thread']),
             '      "trigger": %s,' % d(r['trigger']),
             '      "pro": %s,' % d(r['pro']),
             '      "type": %s,' % d(r['type']),
             '      "members": [']
    ms = r['members']
    for i, x in enumerate(ms):
        lines.append('        ' + d(x) + (',' if i < len(ms) - 1 else ''))
    lines += ['      ]', '    }', '  ]', '}']
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    m = model()
    open(OUT, 'w', encoding='utf-8').write(dump(m))
    json.loads(open(OUT, encoding='utf-8').read())
    print('写出', os.path.relpath(OUT, os.path.join(HERE, '..', '..')), len(m['roots'][0]['members']), '个 JKI')
