#!/usr/bin/env python3
"""功能测试：仿真 top.v、build/rom_src.v 与前置调用（../front_call.v），用例与检查见 ../sim_call.py，结果写 build/test.json。

fpga/rom-1wire：读侧 clk_rd 100 MHz（仿真中的行为模型），txd 单线 4B5B＋NRZI；tb 的接收方用自己的过采样时钟（约 400 MHz，
比 4 倍偏快 0.12%）从 txd 恢复时钟并解码。期望帧由 595 个入口的字符串用 str.encode('ascii') 独立算出（不经过 rom 表）：
非 0x00 字节（高位在前），不含 done；单字符 0x00 是空帧。报错帧解码为 ERR0（原因 0：溢出）。
需要 iverilog、vvp；先运行 gen_rom_v.py 与 ../gen_demo.py rom-1wire。
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from sim_call import run_all
from gen_jkm import strings

S = strings()
expect = [''.join('{:08b}'.format(x) for x in s.encode('ascii') if x) for s in S]
demo = [s['entry'] for s in json.load(open(os.path.join(HERE, 'build', 'demo_seq.json'), encoding='utf-8'))['steps']]
sample = lambda fr: [{'request': 'G1.Q%d' % (k + 1), 'string': S[k], 'frame': fr.get(k)}
                     for k in (0, 65, 97, S.index('zh'), S.index('zhong'), S.index('zhuang'), 594)]
sweep = sum((10 * len(e) / 8 + 20) / 2 for e in expect)      # 最高速度一遍的 50 MHz 周期数（每帧 10n＋20 个 100 MHz 符号）
run_all('rom-1wire', len(S), lambda k: expect[k], 'ERR0', demo, sweep, sample, rom=True)
