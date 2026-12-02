#!/bin/sh
# rom.jkm.json（ASCII 与拼音的并行级联）：核对模型、按层级生成源数据存储、仿真、综合、布局布线、生成位流并提取布局数据。
# 需要 OSS CAD Suite（yosys、nextpnr-ecp5、ecppack、iverilog）在 PATH 中。布局布线参数是 pnr.py 比较后选定的一组（见 opt.json）：竖带分区 O2Q3S11I11F15（floorplan.py）、heap 布局器、router2、种子 7（2026-12-01 改输出引脚后，种子 5 布不下，1—9 中 3、6、7 布得下，选 50 MHz 余量最大的 7）。
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 gen_jkm.py && python3 check_jkm.py | tee build/check_jkm.txt     # 模型：assets/rom/rom.jkm.json，按 JKRD8 第 9 节核对
python3 gen_rom_v.py                          # 按模型层级生成 build/rom_src.v、rom_params.vh、rom_expand.vh
python3 ../gen_demo.py rom "${DEMO:-ni hao}"   # “固定”调用方式的文字（可用环境变量 DEMO 设置），写 build/demo_seq.vh
python3 sim_test.py                           # iverilog 功能仿真，按 clk_out 下降沿取帧，逐帧与期望比对，写 build/test.json
yosys -q -l build/yosys.log -p 'read_verilog -Ibuild top.v build/rom_src.v ../front_call.v; synth_ecp5 -top top; stat; write_json build/top.json'
nextpnr-ecp5 --25k --package CABGA256 --lpf top.lpf --json build/top.json --pre-place floorplan.py \
  --placer heap --router router2 --seed "${SEED:-7}" \
  --write build/routed.json --report build/report.json --textcfg build/top.config > build/nextpnr.log 2>&1
ecppack --compress build/top.config build/top.bit
python3 extract.py
cp build/layout.json layout.json                 # 页面 web/fpga/?i=rom 读取 fpga/rom/layout.json 与 page.json
