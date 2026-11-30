#!/bin/sh
# 综合、布局布线并提取布局数据。需要 OSS CAD Suite（yosys、nextpnr-ecp5、ecppack）在 PATH 中。
# 布局布线参数是 pnr.py 比较后选定的一组（见 opt.json）：引脚 P1、按“引脚-输出-流程调度-FIFO-源数据存储-输入触发-前置占位”排列、位于 EBR 行下方的竖带分区 E3（每个 PFU 只放一个部分，EBR 在区域边上）、heap 布局器、router2、种子 3（网表由 ASCII.jkm.json 推出的表生成后重新比较过种子）；换成前置调用后 FIFO 带放宽到 3 列、前置调用 8 列（floorplan.py）。
set -e
cd "$(dirname "$0")"
mkdir -p build
python3 gen_jkm.py && python3 check_jkm.py | tee build/check_jkm.txt     # 模型：assets/ascii-bit-design/ASCII.jkm.json，按 JKRD8 第 9 节核对
python3 gen_rom_v.py                          # 从模型推出 rom 表，写 build/rom_table.vh
python3 ../gen_demo.py ascii-rom "${DEMO:-0-0.cc}"   # 第 4 种调用模式的示例（可用环境变量 DEMO 设置），写 build/demo_seq.vh
python3 sim_test.py                           # iverilog 功能仿真，逐帧与表比对，写 build/test.json
yosys -q -l build/yosys.log -p 'read_verilog -Ibuild top.v ../front_call.v; synth_ecp5 -top top; stat; write_json build/top.json'
nextpnr-ecp5 --25k --package CABGA256 --lpf top.lpf --json build/top.json --pre-place floorplan.py \
  --placer heap --router router2 --seed 3 \
  --write build/routed.json --report build/report.json --textcfg build/top.config > build/nextpnr.log 2>&1
ecppack --compress build/top.config build/top.bit
python3 extract.py
cp build/layout.json layout.json                 # 页面 web/fpga/?i=ascii-rom 读取 fpga/ascii-rom/layout.json 与 page.json
