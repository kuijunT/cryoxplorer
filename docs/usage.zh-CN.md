# 命令行指南

[English](usage.md) · **简体中文** · [CLI 参数参考](cli-parameters.zh-CN.md) · [四课教程](README.zh-CN.md#命令行四课) · [图形工作台](workbench.zh-CN.md)

先在 Linux 上[安装计算端和所需工具](installation.zh-CN.md)，按所选方法准备模型、资源 YAML 或参考 CIF。从源码根目录运行示例，每次新建实验都使用新的输出和控制目录。

## 常用命令

将 `RUN` 替换为包含 `run.json` 的控制目录。按化学式运行的记录使用 schema 3，显式任务使用 schema 4。也可在[工作台只读登记](workbench.zh-CN.md#提交观察和恢复)这两类运行，查看已有结果。

| 目标 | 命令 |
| --- | --- |
| 查看提交参数 | `matcsg run --help` |
| 查看进度 | `matcsg status RUN --json` 或 `matcsg status RUN --watch` |
| 用一个工作进程续跑 | `matcsg resume RUN --workers 1` |
| 匹配参考结构或筛选候选 | `matcsg match --help` 或 `matcsg select --help` |
| 构建数据集或运行基准测试 | `matcsg dataset build --help` 或 `matcsg benchmark --help` |

## 从输入选择生成器

命令行 YAML 的 `model_dir` 要指向具体模型，例如 `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20`。工作台可按[项目目录](generator-installation.zh-CN.md)自动匹配模型。参见[条件范围和批量示例](generation-controls.zh-CN.md)。联合目标按行配对，生成后的结构仍需单独计算目标性质。

| 目标 | 入口 | 数量的含义 |
|---|---|---|
| AIRSS 随机搜索 | `--formula Si` 或 `--csv`，可指定 `--seed-cell` | `--num-structures N` 为每公式最多 N 次尝试（含失败），默认 1 |
| TCSP 模板替换 | 固定 formula/CSV 与资源 YAML | `--topn` 选择模板 formula，`--num-structures` 截取有序候选池，不指定时保留全部 |
| PyXtal 固定空间群 | formula 加空间群/公式单元数 YAML | 默认一次构造，拒绝的样本可使有效池比申请数小 |
| MatterGen | `unconditional`、`chemical_system` 或 `property` 任务 | 9 个模型，指定元素时要求集合一致，比例可变 |
| CrystalFlow | `formula`、`unconditional` 或 `property` 任务 | 4 个模型，CSP 固定完整晶胞组成，可指定压力。DNG 可指定形成能 |

先做[第一课](../examples/01-prepare-inputs/README.zh-CN.md)，再选择[生成命令](../examples/02-generate/README.zh-CN.md)。显式任务的 YAML 用 `version: 1`、`generator`、`generator_config` 和 `tasks`；每项包含唯一的 `task_id`、`generation_mode`、`conditions`。模式和权重必须对应。task 中的 `generator_config` 相对任务文件解析，模型配置的相对资源路径相对该配置文件；请在 YAML 中直接填写路径。

## 执行与输出

- 只生成时省略后端。生成后弛豫时显式提供 `--backend symmetrix|ase|torch_sim` 和适用的模型；`--generate-only` 与后端互斥。`--device` 选择弛豫设备，生成器设备在 YAML 的 `runtime.device`。线程和配额应与分配资源相符。
- 新运行默认使用 `FIRE`，最大力收敛阈值为 `0.1 eV/Å`，最多优化 200 步。ASE 预设仅支持 CPU，Symmetrix 支持 `cpu` 或 `cuda`，`torch_sim` 还可用 `cuda:0` 等编号设备。
- **外部压力**以 GPa 为单位。在[核对过的 AIRSSpy 0.1.4 构建](installation.zh-CN.md#airsspy-与零压弛豫)中，Symmetrix 和 ASE/MACE 使用 `--pressure 0` 会固定晶胞，仅优化原子位置。默认 `--pressure 0.001` 允许晶格常数和夹角变化，对应 1 MPa。严格零压变胞需要单独控制晶胞自由度。torch_sim 走另一条路径。
- 固定组成候选已经存在时，可以新建重放任务，传入包含 `FORMULA/generation/*.cell` 的库根目录。需要显式后端。参见[直接弛豫和重放示例](../examples/03-relax/README.zh-CN.md)。
- `--output-dir` 存结构，`--run-dir` 保存控制文件。formula 结构位于 `FORMULA/generation/` 和 `FORMULA/relax/BACKEND/RUN_ID/`；条件任务按 `tasks/TASK_ID/` 分开。控制目录下的候选终态 JSON 是提交依据。
- 默认两个目录共享 RUN_ID，位于任务根目录的 `outputs/` 与 `runs/`。纯命令行 formula 采用启动目录，有显式 AIRSS seed 且无 CSV 时采用 seed 父目录。每个 CSV 都在自己的父目录启动独立 run；重复 `--formula` 可在一个 run 中处理多个公式。
- 生成器的 `sampling_batch_size` 控制模型采样批量。用 `torch_sim` 重放候选时，同时设置 `--chunk-size 2 --batch-size 2` 可让每批最多弛豫 2 个结构。直接 AIRSS 搜索不会向 AP 传入弛豫批量。
- 手动模式下，本地用 `--workers` 控制同一 run 内的并发。在 Slurm 上按站点提供 `--executor slurm`、CPU/内存和必要的 GPU 配额。模型采样不要在登录节点直接执行。手动预演请使用新控制目录。
- `matcsg status RUN --json` 查看计数，`--watch` 持续观察。中断后执行 `matcsg resume RUN` 复用原配置与已冻结候选。已有 commit 不重复提交。固定 seed 的独立 GPU 运行可能有差异。

### 预演之后如何启动

| 预演命令 | 预演结果 | 开始计算 |
| --- | --- | --- |
| 手动 `run --dry-run` | 创建控制目录，保存运行配置 | 对输出的控制目录执行 `matcsg resume RUN`。重复使用同一目录执行 `run` 会报错。 |
| [自动计算](automatic-computing.zh-CN.md#命令行) `run --auto-optimize --dry-run` | 只打印计划，不创建运行，不启动试算 | 去掉 `--dry-run`，重新执行 `run`。 |
| `resume RUN --dry-run` | 读取已有记录，检查执行请求 | 去掉 `--dry-run`，继续执行 `resume`。自动运行已保存并发计划，省略 `--workers`。 |

Slurm 续跑时重新传入 `--executor slurm` 和调度参数。完整的本机 CPU 操作见[生成并匹配 NaCl](cli-parameters.zh-CN.md#example)。

## 判断结果

`DONE` 表示任务达到了停止条件。科学结果应查候选状态，如只生成的 `GENERATED`、弛豫后的 `CONVERGED` 或 `NONCONVERGED`。生成或准备出错时查 `generation.log` 与进度记录，弛豫出错时查 `ap.log` 及终态原因。

`matcsg match` 读取指定 run 的已提交记录。参考 CSV 中的 `reference_cif` 相对 CSV 解析。`--stage generation` 比较初始候选，默认 `relax` 只比较已验证的收敛终态，`both` 分阶段出表。默认 `--top-n all`；数值 top-N 只适用于 relax。默认晶格容差 0.2、位点容差 0.3（归一化距离）、角度容差 5°。指定 `--structures-output-dir` 会复制命中的结构。

`matcsg select` 按每原子焓排名。变组成任务需以 `--task-id` 选择任务，在包含多个组成时用 `--composition` 限定可比候选。参见[第四课的真实 CSV 和完整命令](../examples/04-analyze/README.zh-CN.md)。更多参数可执行 `matcsg run --help`、`matcsg match --help` 和 `matcsg select --help`。
