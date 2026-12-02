#!/usr/bin/env python3
"""功能测试：仿真 top.v、build/rom_src.v 与前置调用（../front_call.v），用例与检查见 ../sim_call.py，结果写 build/test.json。

读侧在板载 50 MHz 下每个周期发一位，tb 在 clk_out 下降沿按 frame 取帧。
期望帧由 595 个入口的字符串用 str.encode('ascii') 独立算出（不经过 rom 表）：非 0x00 字节（高位在前）＋ done=1；
单字符 0x00 的帧只有 done 一位。报错帧 49 个 1 加原因位 0。需要 iverilog、vvp；先运行 gen_rom_v.py 与 ../gen_demo.py rom。
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from sim_call import run_all
from gen_jkm import strings

S = strings()
expect = [''.join('{:08b}'.format(x) for x in s.encode('ascii') if x) + '1' for s in S]
demo = [s['entry'] for s in json.load(open(os.path.join(HERE, 'build', 'demo_seq.json'), encoding='utf-8'))['steps']]
sample = lambda fr: [{'request': 'G1.Q%d' % (k + 1), 'string': S[k], 'frame': fr.get(k)}
                     for k in (0, 65, 97, S.index('zh'), S.index('zhong'), S.index('zhuang'), 594)]
sweep = sum(len(e) + 2 for e in expect)                       # 最高速度一遍的 50 MHz 周期数（每位一个周期，帧间 2 个）
run_all('rom', len(S), lambda k: expect[k], '1' * 49 + '0', demo, sweep, sample, rom=True)
