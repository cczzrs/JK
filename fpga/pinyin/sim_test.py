#!/usr/bin/env python3
"""功能测试：仿真 top.v 与前置调用（../front_call.v），用例与检查见 ../sim_call.py，结果写 build/test.json。

期望帧由 assets/pinyin/entries.json 的字符串用 str.encode('ascii') 独立算出（不经过 rom 表）：字符串的字节（高位在前）＋ done=1；
报错帧 49 个 1 加原因位 0。需要 iverilog、vvp；先运行 gen_rom_v.py 与 ../gen_demo.py。
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from sim_call import run_all
from gen_jkm import TABLE

S = json.load(open(TABLE, encoding='utf-8'))['entries']
expect = [''.join('{:08b}'.format(x) for x in s.encode('ascii')) + '1' for s in S]
demo = [s['entry'] for s in json.load(open(os.path.join(HERE, 'build', 'demo_seq.json'), encoding='utf-8'))['steps']]
sample = lambda fr: [{'request': 'Q%d' % (k + 1), 'string': S[k], 'frame': fr.get(k)}
                     for k in (0, S.index('zh'), S.index('zhong'), S.index('zhuang'), 492, 495)]
sweep = sum(len(e) * 2 + 4 for e in expect)
run_all('pinyin', 497, lambda k: expect[k], '1' * 49 + '0', demo, sweep, sample)
