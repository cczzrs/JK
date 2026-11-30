# JK · JKRD8

本项目只维护 **JKRD8（8.0.0）**，不兼容、不维护此前版本。

唯一规则入口是 [JKRD8.md](JKRD8.md)。由它推导的 FPGA 实现设计见 [FPGA.md](FPGA.md)（不是规则来源）。目标芯片：Lattice ECP5（LFE5U-25F，CABGA256）。

- **统筹端**（当前项目当前电脑）：设计与验证的基准，生成对应 FPGA 的运行文件，与运行时的 FPGA 通信并展示状态页面。使用 JavaScript 或 TypeScript。
- **运行端**：在 FPGA 芯片上运行计算，读取并处理传感器数据，控制输出数据并与统筹端通信。主要使用 SpinalHDL；两个 rom 实例（[fpga/ascii-rom/](fpga/ascii-rom/)、[fpga/pinyin/](fpga/pinyin/)）允许手写 Verilog。
- **当前 FPGA 运行板**：Icepi Zero https://github.com/cheyao/icepi-zero/
- **传感器**：Camera OV9281

## 阅读入口

### 设计要点
- **JKI**：节点介绍，输入触发any / all ， EX计算，触发输出，输出并行。- 计算节点
- **JKS**：模块介绍，引擎选择，输入触发any / all ， JKI计算，触发输出，输出并行/串行/并串行。- 处理单元
- **trigger触发方式**：输入触发 any / all
- **EX计算映射**：J [AND]，K [XOR]
- **publish传播方式**：result，always、zero、one、never、always_changed、zero_changed、one_changed
- **事务**：
- **环**：
- **处理单元**：JKS in FPGA 
- **执行引擎**：JKM in FPGA with sensor
- **JKM**：模型介绍，引擎选择，输入触发any / all ， JKS计算，触发输出，输出并行/串行/并串行。- 运行模型

- **快照**：延后处理（[JKRD8](JKRD8.md) §15.2 第 2 项）。
- **示例**：[JKRD8](JKRD8.md) 第 13 节的 M_FLOW、M_PATH、M_SYNC、M_TX、M_NEST、M_REG；ASCII 全表 [ASCII.jkm.json](assets/ascii-bit-design/ASCII.jkm.json)（§11.4）；FPGA 实例 ASCII 全表 rom 与拼音前缀 rom（[FPGA.md](FPGA.md) §3.5、§3.6）。
- **web展示页**：[web/fpga/](web/fpga/index.html) 展示 FPGA 实例的布局布线、rom 表查询与测试结果；只做展示，不求值（[JKRD8](JKRD8.md) 第 14 节）。

## 仓库结构

| 路径 | 内容 |
| --- | --- |
| [JKRD8.md](JKRD8.md) | 规则 8.0.0，唯一规则入口 |
| [FPGA.md](FPGA.md) | 由 JKRD8 推导的 FPGA 实现设计与实测 |
| [AGENTS.md](AGENTS.md) | 协作要求 |
| [SpinalHDL.md](SpinalHDL.md) | 运行端 SpinalHDL（空，待写） |
| [docs/](docs/) | [维护记录](docs/jkrd8-maintenance.md)、[8.0.0 修改稿](docs/jkrd8-proposal-2026-11-25.md)、[FPGA 优化清单](docs/jkrd8-fpga-backlog.md) |
| [assets/](assets/) | JKM 模型：`ascii-bit-design/`（ASCII 全表）、`pinyin/`（拼音前缀与入口顺序） |
| [fpga/ascii-rom/](fpga/ascii-rom/)、[fpga/pinyin/](fpga/pinyin/) | 两个 FPGA 实例：生成与核对模型、推出 rom 表、Verilog、仿真、综合与布局布线脚本；`layout.json` 是布局布线数据，`page.json` 是页面用的实例说明；`build/` 是生成物，不入库 |
| [web/fpga/](web/fpga/index.html) | 实例页面：芯片布局（3D）、查表、五个部分、测试、资源、布局布线比较、数据 |

### web/fpga

![web/fpga 页面：拼音查表实例的芯片布局标签页](assets/pinyin/pinyin.png)

## 运行

重做一个实例（需要 OSS CAD Suite 的 yosys、nextpnr-ecp5、ecppack、iverilog 在 PATH 中）：

```bash
sh fpga/ascii-rom/build.sh
```

```bash
sh fpga/pinyin/build.sh
```

查看实例页面：在仓库根目录起本地服务，再打开 http://127.0.0.1:8330/web/fpga/（`?i=ascii-rom` 或 `?i=pinyin` 切换实例）。

```bash
python3 -m http.server 8330 --bind 127.0.0.1
```

## TODO

### 一、待处理区

#### 1. 计算单元

#### 2. thread 引擎

### 二、延后处理区

#### web 展示页

内容、交互与验收等用户明确要求（[JKRD8](JKRD8.md) §15.2 第 8 项）。现有的 [web/fpga/](web/fpga/index.html) 只展示 FPGA 实例。

#### 静态检查

拒绝与报告的工具延后（[JKRD8](JKRD8.md) §15.2 第 10 项）。

#### 验证与工程

#### 环

触发连接不能成环（[JKRD8](JKRD8.md) 第 8 节）。

#### 逐拍语义

已于 2026-11-28 取消：模型按请求求值，只比每批的最终输出值（JKRD8 第 9 节、§10.2）；拍号、区域事务排队、调试级日志都不再定义。

#### 快照

保存与恢复两次请求之间的运行现场，见 JKRD8 §15.2 第 2 项。

#### 共享模型池