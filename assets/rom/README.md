# rom.jkm.json：ASCII 与拼音的并行级联模型

[rom.jkm.json](rom.jkm.json) 把 [ASCII.jkm.json](../ascii-bit-design/ASCII.jkm.json)（7 位 ASCII 全表）与 [pinyin.jkm.json](../pinyin/pinyin.jkm.json)（拼音前缀）合并成一个 JKM。拼音是 ASCII 的组合：拼音只选出每个位置的字符，字节由 ASCII 输出。规则依据是 [JKRD8](../../JKRD8.md) §2.2、§3.2、§3.3 与第 9 节（2026-11-30 修订，见[维护记录](../../docs/jkrd8-maintenance.md)）。

- 一次请求注入一个输入入口，在这一次请求内完成，触发图无环。
- 输出 49 位：data 48 位（6 字节，字符串的 ASCII 字节，后补 0x00）＋ done 1 位，与原 pinyin.jkm.json 的输出相同。
- 原来的两个模型保留不动，[fpga/ascii-rom/](../../fpga/ascii-rom/) 与 [fpga/pinyin/](../../fpga/pinyin/) 两个 FPGA 实例仍用它们。本模型的 FPGA 实例在 [fpga/rom/](../../fpga/rom/)（[FPGA.md](../../FPGA.md) 3.8 节）。

## 结构

![rom.jkm.json 的层级结构](rom.svg)

JKM 只有一个根 G1，它包住全部内容。路径从根写起，子 JKS 内部的编号各自从 Q1 开始，例如 `G1.G2.Q468`、`G1.G5.Q3`。

| 部分 | 路径 | 数量 | 说明 |
| --- | --- | --- | --- |
| 单字符入口 | G1.Q1—G1.Q128 | 128 | ASCII 码 k 是 G1.Q(k+1)，JKM 注入（`trigger.any` 为 `[]`） |
| 拼音入口 | G1.Q129—G1.Q595 | 467 | [entries.json](../pinyin/entries.json) 中长度 ≥ 2 的前缀，顺序不变，JKM 注入 |
| G2 拼音 | G1.G2 | 520 个 JKI | 普通 JKS。入口 Q1—Q467 由 G1 的拼音入口触发；位置字符 Q468—Q520 共 53 个，每个 (位置 i, 字符 c) 一个，由“第 i 个字符是 c”的入口触发，不足 6 个字符的位置 c = 0x00 |
| 级联点 | G1.Q596—G1.Q754 | 159 | 每个 (位置 i, 字符 c) 一个，由 G2 的位置字符或单字符入口触发，再触发 G(2+i) 中字符 c 的入口 |
| G3 | G1.G3 | 152 个 JKI，入口 128 | 位置 1 的 ASCII rom，照抄 ASCII.jkm.json 的根，只把入口的 `trigger` 换成级联点 |
| G4—G8 | G1.G4—G1.G8 | 入口依次 10、8、7、4、2 | 位置 2—6 的 ASCII rom，只保留这个位置会调用的字符 |
| data | G1.Q755—G1.Q802 | 48 | 第 i 字节读 G(2+i) 的 B7…B0 |
| done | G1.Q803 | 1 | `trigger.all` 等 G3—G8 的 6 个 done |

各位置会调用的字符：

| 位置 | ASCII rom | 字符 | 级联点数 |
| --- | --- | --- | --- |
| 1 | G3 | 全部 128 个（单字符入口用到所有字符） | 128 |
| 2 | G4 | a e h i n o r u v ＋ 0x00 | 10 |
| 3 | G5 | a e g i n o u ＋ 0x00 | 8 |
| 4 | G6 | a g i n o u ＋ 0x00 | 7 |
| 5 | G7 | g i n ＋ 0x00 | 4 |
| 6 | G8 | g ＋ 0x00 | 2 |

## 一次请求的流程

**拼音 zhong**（注入 G1.Q590）：

1. G1.Q590 触发 G2 的入口 G1.G2.Q462。
2. G2 的 6 个位置字符通知：Q490 (1, z)、Q493 (2, h)、Q506 (3, o)、Q512 (4, n)、Q516 (5, g)、Q519 (6, 0x00)。
3. 它们各触发一个级联点：G1.Q718、Q727、Q740、Q746、Q750、Q753。
4. 级联点并行触发 6 份 ASCII rom 的入口：G3.Q123 'z'、G4.Q4 'h'、G5.Q7 'o'、G6.Q5 'n'、G7.Q2 'g'、G8.Q1 0x00。
5. data 读出 7A 68 6F 6E 67 00；6 个 done 都到达，G1.Q803 = 1。

**单字符 A**（注入 G1.Q66）：不经过 G2，直接触发级联点 G1.Q661 (1, 'A') 与位置 2—6 的 0x00 级联点（G1.Q724、Q734、Q742、Q749、Q753）。data 为 41 00 00 00 00 00，done = 1。

## 设计取舍

- **最外层包成 JKS**：JKM 不直接包含 JKI（§11.1），级联点与输出节点放在 G1 里；G1 是 G2、G3—G8 的上一级，按 §3.2，它的直接成员可以触发它们的入口。
- **补 0x00**：没有字符的位置也调用 0x00，6 份 ASCII 每次都触发，done 的 `trigger.all` 固定等 6 个，没用的字节也不会留下上一次的值。
- **G2 不写 rom**：rom 的输出成员每次请求都通知（§3.3），表达不了“只调用选中的字符”；G2 是普通 JKS，只有选中的位置字符通知。
- **裁剪副本**：子 JKS 的入口不能是 `[]`（§2.2），位置 2—6 不会调用的字符没有上游，所以 G4—G8 只保留会调用的字符。
- **子 JKS 写 rom**：G3—G8 是子 JKS，按 §3.3（2026-11-30 起根与子 JKS 都可以写 rom）执行纯组合查表；它们的输出成员是被 G1 的 data、done 引用的 8 个数据位与 done。

## 生成与核对

```bash
python3 fpga/rom/gen_jkm.py
```

```bash
python3 fpga/rom/check_jkm.py
```

[gen_jkm.py](../../fpga/rom/gen_jkm.py) 从 ASCII.jkm.json 与 entries.json 生成本模型。[check_jkm.py](../../fpga/rom/check_jkm.py) 用 [jkm_eval.py](../../fpga/pinyin/jkm_eval.py) 按第 9 节求值，约 1 分钟，核对：

- 结构：595 个入口与 JKM.input 一致，触发图无环，G3 与 ASCII.jkm.json 的根只差入口的 `trigger`；每个 JKS 的入口只由同级 JKS、上一级 JKS 的直接成员触发（§3.2）；rom 结构封闭（§3.3）。
- 595 个入口逐个注入，49 位都等于字符串的 ASCII 字节（期望值由 `str.encode('ascii')` 独立算出）＋ done 1。
- 表能推出（§3.3）：G3—G8 的配对节点逐对穷举 4,420 次，输出只取决于入口。
- 2 万次随机请求一致。
