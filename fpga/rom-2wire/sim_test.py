#!/usr/bin/env python3
"""功能测试：仿真 top.v、build/rom_src.v 与前置调用（../front_call.v），用例与检查见 ../sim_call.py，结果写 build/test.json。

fpga/rom-2wire：读侧板载 50 MHz，门控 clk_out＋sdo，连续文本、不标边界；tb 在 clk_out 下降沿采样 sdo，每 8 位一个字节。
sim_call 按请求顺序与期望长度把字节流切回每次请求的帧再逐帧比较（等于核对整条文本）。期望由字符串用 str.encode('ascii') 独立算出：
非 0x00 字节（高位在前）；单字符 0x00 不发任何位。报错是 0xFF 与 0x80（溢出）。需要 iverilog、vvp；先运行 gen_rom_v.py 与 ../gen_demo.py rom-2wire。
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
sweep = sum(max(len(e), 3) for e in expect)                  # 最高速度一遍的 50 MHz 周期数（每位一个周期，空项占 3 个周期）
run_all('rom-2wire', len(S), lambda k: expect[k], '1111111110000000', demo, sweep, sample, rom=True)
