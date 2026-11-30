#!/bin/sh
# 拼音 rom：核对模型、推出表、仿真、综合、布局布线、生成位流并提取布局数据。需要 OSS CAD Suite（yosys、nextpnr-ecp5、ecppack、iverilog）在 PATH 中。
# 布局布线参数是 pnr.py 比较后选定的一组（见 opt.json）：引脚 P1（与 ascii-rom 相同）、竖带分区 O2Q2S10I8F14（floorplan.py）、heap 布局器、router2、种子 1。
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 gen_jkm.py && python3 check_jkm.py | tee build/check_jkm.txt     # 模型：assets/pinyin/pinyin.jkm.json，按 JKRD8 第 9 节核对
python3 gen_rom_v.py                          # 从模型推出 rom 表，写 build/rom_table.vh、build/rom_expand.vh
python3 sim_test.py                           # iverilog 功能仿真，逐帧与期望比对，写 build/test.json
yosys -q -l build/yosys.log -p 'read_verilog -Ibuild top.v; synth_ecp5 -top top; stat; write_json build/top.json'
nextpnr-ecp5 --25k --package CABGA256 --lpf top.lpf --json build/top.json --pre-place floorplan.py \
  --placer heap --router router2 --seed 1 \
  --write build/routed.json --report build/report.json --textcfg build/top.config > build/nextpnr.log 2>&1
ecppack --compress build/top.config build/top.bit
python3 extract.py
cp build/layout.json layout.json                 # 页面 web/fpga/?i=pinyin 读取 fpga/pinyin/layout.json 与 page.json
