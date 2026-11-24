# 双语教程验收 · 2026-11-19

在 Linux 的现有 Core 环境（Python 3.12.9，PyXtal 1.1.5）使用工作树版本验证。基线 HEAD 为 `82c7fdeb7f`，含执行前已存在的 Generator 更改。所有新任务均使用独立临时目录、本地 executor 和单 worker。测试从源码检出运行，无需改动生产数据。

| 教程 | 实际检查 | 结果 |
|---|---|---|
| [01 输入](../../../examples/01-prepare-inputs/README.zh-CN.md) | 将模板中的示意路径换成本机资源，调用 Core 的 `load_task_config` 读取四个 GPU task；检查参考 CSV 与 CIF 解析 | 得到 unconditional、Li/O chemical_system、Na4Cl4 formula 和 unconditional DNG 的对应配置；CIF 用显式 P1 恒等操作列出全部八个位点 |
| [02 生成](../../../examples/02-generate/README.zh-CN.md) | AIRSS Si、独立 Si/C CSV、TCSP SrTiO3（topn=1）、PyXtal NaCl | 分别提交 1、2、1、1 个 GENERATED 记录 |
| [03 弛豫](../../../examples/03-relax/README.zh-CN.md) | PyXtal 直接生成加弛豫，以及从第二课 NaCl 库重放；AP/Symmetrix CPU，现有 2023-12-03-mace-128-L1_epoch-199.model | 两条路径各 1 个 CONVERGED；每个晶胞均含 Na、Cl 各 4 个 |
| [04 分析](../../../examples/04-analyze/README.zh-CN.md) | 执行 status、generation 匹配、both 匹配、select、完成后 resume 和离线 CSV 汇总 | 单独 generation 命中 1 次；重放的同一候选在两个阶段各命中 1 次；选出 1 个收敛结构，每原子焓 −3.381894875 eV；resume 后仍为 1 条终态记录 |

[教学 CSV](../../../examples/04-analyze/formula_summary.csv) 来自真实的 both 匹配。已以最终参考 CIF 再跑匹配，并逐字段与随附表对比，只有指向同一参考的路径改为相对路径。参考结构为人工构造的理想岩盐，不是 MP 记录。该检查验证操作与计数，不能用来推断普遍的生成成功率。

**文档检查。** 四组教程的 15 段英文 Bash 与对应中文命令逐段相同并通过 `bash -n`。检查了现行首页、教程、示例和迁移索引的本地链接。开发文件移动时按 SHA256 核对移动前后的工作树内容，再修正现行文档的相对链接。原始 README 快照与笔记本保持原样。[文件迁移对照](../../README.md)

**验证边界。** GPU 的四组模板本次通过实际资源配置解析，未重新申请 GPU 或执行模型推理。先前的[模型实测报告](../../implementation/p4-deep-generators-20261119/report.md)记录了各模式 3 个 CLI 候选，以及 MatterGen chemical_system 和 CrystalFlow CSP 的小规模弛豫。本次未验证干净环境安装、Slurm 数组或新一轮 GPU 弛豫。
