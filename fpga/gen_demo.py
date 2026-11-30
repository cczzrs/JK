#!/usr/bin/env python3
"""把示例文字写成前置调用（front_call.v）第 4 种模式的入口顺序：<实例>/build/demo_seq.vh 与 demo_seq.json。

用法：python3 gen_demo.py ascii-rom "0-0.cc"    或    python3 gen_demo.py pinyin "ni hao"
- ascii-rom：每个字符一次请求，入口编号 = ASCII 码（入口 Q(码+1)）。
- pinyin：与页面查表相同的逐字母前缀：字母依次请求 n、ni……（当前前缀必须是 entries.json 中的入口）；
  1—5、空格、' 是结束符，各自请求一次并清空前缀。
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENDS = set("12345 '")


def seq(inst, text):
    if inst == 'ascii-rom':
        if not text or any(ord(c) > 127 for c in text):
            sys.exit('示例必须是非空的 7 位 ASCII 文字')
        return [(ord(c), c) for c in text]
    S = json.load(open(os.path.join(HERE, '..', 'assets', 'pinyin', 'entries.json'), encoding='utf-8'))['entries']
    at = {s: i for i, s in enumerate(S)}
    out, cur = [], ''
    for c in text:
        if c in ENDS:
            out.append((at[c], c)); cur = ''
        else:
            cur += c
            if cur not in at:
                sys.exit('“%s”不是拼音前缀入口（ü 写作 v）' % cur)
            out.append((at[cur], cur))
    if not out:
        sys.exit('示例不能为空')
    return out


def main():
    inst, text = sys.argv[1], sys.argv[2]
    s = seq(inst, text)
    if len(s) > 2048:
        sys.exit('示例最多 2048 次请求')
    b = os.path.join(HERE, inst, 'build')
    os.makedirs(b, exist_ok=True)
    with open(os.path.join(b, 'demo_seq.vh'), 'w', encoding='utf-8') as f:
        f.write('// gen_demo.py 生成：示例“%s”的入口顺序（第 i 步请求的入口编号，入口 Q(编号+1)）\n' % text.replace('\n', ' '))
        f.write('localparam DL = %d;\n' % len(s))
        f.write('function [W-1:0] demo_at(input [10:0] i);\n    case (i)\n')
        for i, (k, c) in enumerate(s):
            f.write('        %d: demo_at = %d;   // %s\n' % (i, k, repr(c)))
        f.write('        default: demo_at = 0;\n    endcase\nendfunction\n')
    json.dump({'text': text, 'steps': [{'entry': k, 'string': c} for k, c in s]},
              open(os.path.join(b, 'demo_seq.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('示例“%s”：%d 次请求' % (text, len(s)))


if __name__ == '__main__':
    main()
