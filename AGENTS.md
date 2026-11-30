# JK 协作要求（JKRD8 · FPGA）

- 开发方向只有一个：让 JKRD8 模型在 FPGA 芯片上运行，目标芯片是 Lattice ECP5（用户 2026-11-25）。仓库只保留与这个方向有关的规则、示例、参考执行器和 FPGA 实现，其他方向的内容不再维护。
- 唯一规则入口是 [JKRD8.md](JKRD8.md)；需要理解项目整体时先读 [README.md](README.md)。本项目只维护 8.0.0，不兼容、不迁移此前版本，不从旧版本、旧附件或代码补默认规则。
- [FPGA.md](FPGA.md) 是由 JKRD8 推导的实现设计，不是规则来源；与 JKRD8 冲突时以 JKRD8 为准。
- 修改 README.md 或 JKRD8.md 正文须有用户明确指令，并在 [维护记录](docs/jkrd8-maintenance.md) 列出修改前后差异。