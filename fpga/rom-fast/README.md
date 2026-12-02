# fpga/rom-fast：rom.jkm.json 的提速版 FPGA 实例

[assets/rom/rom.jkm.json](../../assets/rom/rom.jkm.json)（ASCII 与拼音的并行级联）在 Icepi Zero（ECP5 LFE5U-25F，CABGA256）上的实现，是 [fpga/rom/](../rom/) 的提速版。fpga/rom/ 保留不动。

用户 2026-12-01 指令：输出提速，用这三种做法：
1. 去掉不必要的开销：done 每帧都是 1，不发；帧间空隙从 2 个周期减到 1 个。
2. 双沿发送。
3. 用 PLL 提高读侧时钟。

帧边界仍用 frame 引脚标出。

## 结果

| | fpga/rom | fpga/rom-fast |
| --- | --- | --- |
| 读侧时钟 | 板载 50 MHz | PLL 100 MHz（布局布线后最高 114.43 MHz） |
| 每周期位数 | 1（单沿） | 2（双沿） |
| 线速 | 50 Mbit/s | 200 Mbit/s |
| 帧 | 字节＋ done，9—49 位；帧间 2 个周期 | 字节，8—48 位；帧间 1 个周期 |
| 595 个入口正序一遍 | 14,729 个 50 MHz 周期，294.6 µs | 7,071 个 100 MHz 周期，70.7 µs |
| 帧率（正序） | 约 202 万帧／秒 | 约 841 万帧／秒 |
| 有效数据 | 约 43.9 Mbit/s | 约 183.2 Mbit/s |
| 固定“ni、空格、hao” | 约 263 万帧／秒 | 约 1111 万帧／秒 |

暂停 0 档时，内部调用每个 50 MHz 周期都能发请求，所以速度由输出决定；FIFO 将满时调用等待，不会溢出报错。

## 结构

```text
板载 50 MHz ── u_front（595 根通知线）─► u_input（v、multi）─► u_sched（ok／报错）
                                     └─► u_src：u_pinyin（G2）→ u_call（159 个级联点）→ u_ascii1—6（G3—G8）─q─► u_fifo（jiang.pinyin.FIFO）
PLL clk_rd 100 MHz ─────────────────────────────────────────── 读侧 ─► u_out ─► ODDR ─► sdo、frame
PLL clk_rd90（100 MHz，相移 90°）────────────────────────────────────────────► ODDR ─► clk_out
```

- **写侧**与 fpga/rom 相同，都在板载 50 MHz：
  - 前置调用 [../front_call.v](../front_call.v)：4 种调用方式、4 档暂停，LED 对应。
  - 输入触发：两拍。
  - 源数据存储：按模型层级由 [gen_rom_v.py](gen_rom_v.py) 生成，两拍。
  - FIFO 写口。
- **PLL**（[pll.v](pll.v)，`ecppll -i 50 -o 100 --clkout1 100 --phase1 90` 生成）：
  - clk_rd 驱动读侧逻辑。
  - clk_rd90 只驱动 clk_out 的 ODDR。
  - PLL 锁定前，读侧保持复位。
- **jiang.pinyin.FIFO**（模块名 `jiang_pinyin_fifo`）：
  - 异步 FIFO，深 1024、宽 30，用 2 块 EBR。
  - 写侧 50 MHz，读侧 clk_rd。
  - 将满 afull 给前置调用作背压。
  - 读侧另给出 ready（非空已持续三个周期）。ready 必须放在 FIFO 里：如果放在输出模块里，empty 的查找表会和输出模块的触发器打包进同一个切片，两个分区都放不下。
- **输出**（clk_rd 域）：
  - 开始发一帧时就从 FIFO 取走这一项，所以帧间只要 1 个周期。
  - FIFO 读出（EBR 时钟到输出约 5.8 ns）先打一拍再算帧长；不打拍时 clk_rd 只有 86—89 MHz。
  - 一帧发完时给出 fend，同步到 50 MHz 后用于前置调用的在途计数与暂停。

## 帧格式与接线

- **sdo**（13 号针）：双沿，每个 clk_rd 周期两位。第一位在上升沿后，第二位在下降沿后，高位在前，第 1 字节在前。
- **clk_out**（40 号针）：clk_rd 相移 90°。上升沿落在第一位正中，下降沿落在第二位正中。接收方在 clk_out 的两个沿都采样 sdo。
- **frame**（26 号针）：单沿，在 clk_out 上升沿采样。帧内为 1，帧间至少 1 个周期为 0。
- **一帧的内容**：字符串的非 0x00 字节，共 n 个（1—6），8n 位、4n 个周期。
  - 单字符 0x00 发一个 0x00 字节。
  - done 恒为 1，按 JKRD8 §11.3“各行都相同的常量位”省略，接收方自己补上。
  - 接收方按帧长在后面补 0x00，就还原出模型的 48 位 data。
- **报错帧**：56 位（55 个 1 加原因位，0 是溢出、1 是多根线），比最长的正常帧 48 位还长；发完后停止。
- **引脚**（同 fpga/rom）：
  - 三根各与一个 GND 针相邻：13 号对 14 号，26 号对 25 号，40 号对 39 号。
  - 彼此隔 6—7 行；在芯片上也不在同一对引脚（X0/Y38、X0/Y20、X0/Y11）。
  - 三个输出都由引脚单元的 ODDRX1F 驱动，8 mA、慢摆率。
  - 针号取自官方 LPF 的注释；GND 位置按树莓派 40 针标准布局，待以板子丝印核对。
  - 每位 5 ns 时，慢摆率是否够用要以接收端实测为准。如果接收端采样出错，可以先试把三个输出改成快摆率（top.lpf 的 SLEWRATE=FAST）。

## 测试与实现

- **仿真**（[sim_test.py](sim_test.py)，经 [../tb_call.v](../tb_call.v) 的 FAST 分支与 [../sim_call.py](../sim_call.py)）：
  - tb 在 clk_out 上升沿采 frame 和第一位，下降沿采第二位；期望帧由字符串用 str.encode 独立算出。
  - 8 项全部通过：
    - 正序：3243 次请求，2565 帧逐帧一致，靠背压不报错。
    - 倒序。
    - 随机：每遍是 595 个入口的一个排列。
    - 固定：ni、空格、hao 循环，LED 每 2^9 个周期一步。
    - 暂停 1、5、10 秒：仿真中缩为 5000、25000、50000 个周期，实测间隔多 4—5 个周期；暂停时 LED 照常闪，步长随档位变。
    - 缓冲满（BP=0）：前 1338 帧一致，之后是报错帧，然后停止。
- **布局布线**（[pnr.py](pnr.py)，见 [opt.json](opt.json)）：
  - 方案 O3Q3S11I11F16，heap、router2、种子 5。
  - 竖带：输出 X2–4、流程调度 X5、FIFO X6–8、源数据存储 X9–19、输入触发 X20–30、前置调用 X31–46，都在 Y26–36。读侧换成 PLL 时钟后，输出带要 3 列，2 列放不下。
  - 外接框 348 格，441 个 PFU，混放 0；总跳数 22,337。
  - 50 MHz 域最高 63.86 MHz，clk_rd 最高 114.43 MHz。
  - PLL 在 X2/Y49。
- **位流**：`build/top.bit`，151,186 字节。

## 运行

```bash
sh fpga/rom-fast/build.sh
```

```bash
openFPGALoader -b icepi-zero fpga/rom-fast/build/top.bit
```

页面：在仓库根目录起本地服务（`python3 -m http.server 8330 --bind 127.0.0.1`），打开 http://127.0.0.1:8330/web/fpga/?i=rom-fast 。

## 文件

| 文件 | 内容 |
| --- | --- |
| top.v | 顶层与输入触发、流程调度、FIFO、输出；ODDRX1F 的仿真模型 |
| pll.v | ecppll 生成的 EHXPLLL（50 → 100 MHz，第二路相移 90°） |
| top.lpf | 引脚与 IO 设置 |
| gen_jkm.py、check_jkm.py | 生成并核对 assets/rom/rom.jkm.json（与 fpga/rom 相同） |
| gen_rom_v.py | 按模型层级生成源数据存储 build/rom_src.v |
| sim_test.py | 功能仿真 |
| floorplan.py、pnr.py、metrics.py、purity.py | 分区、布局布线比较与指标 |
| extract.py、layout.json、page.json | 页面数据 |
| build.sh | 一条命令重做全部 |
