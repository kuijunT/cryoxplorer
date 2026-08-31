# AIRSS Benchmark 运行流程

## 1. 文档目的

本文档描述项目从环境准备、数据集登记、AIRSS 候选生成、三后端弛豫到结构评价和报告输出的完整运行流程。具体命令会随 CLI 实现更新；在 CLI 尚未完成前，本文件定义期望行为和阶段间的数据契约。

## 2. 总览

```text
环境检查
   |
   v
数据集准备与验证
   |
   v
生成并冻结随机候选库
   |
   v
后端数值一致性验证
   |
   v
创建实验清单
   |
   v
粗弛豫 -> 筛选/去重 -> 中等弛豫 -> 筛选/去重 -> 精细弛豫
   |
   v
统一结构匹配与指标聚合
   |
   v
与生成式 CSP 结果公平比较
   |
   v
生成报告并归档实验
```

一次正式 benchmark 不允许跳过候选冻结和后端一致性验证。

## 3. 阶段 0：环境准备

### 输入

- AIRSSpy 开发分支；
- AIRSS 和 `buildcell`；
- ASE、Pymatgen、torch-sim；
- MACE-MPA-0 权重；
- Symmetrix `sobek-opt` 分支及其递归依赖；
- CPU/GPU、编译器、CUDA、Kokkos 和 Slurm 环境。

### 操作

1. 安装各依赖并锁定实际 commit 或包版本。
2. 记录 Python、操作系统、编译器、CUDA、GPU、CPU 和 OpenMP 信息。
3. 检查 `buildcell` 是否可执行。
4. 检查 MACE 模型能否覆盖测试体系中的全部元素。
5. 分别执行 AIRSSpy、ASE、torch-sim 和 Symmetrix 冒烟测试。
6. 验证能量、力、应力和变胞弛豫所需接口可用。

### 输出

- 环境清单；
- 软件版本快照；
- 势函数标识及文件校验和；
- 冒烟测试结果。

环境快照应随实验结果归档，不能只保存在交互式 shell 历史中。

## 4. 阶段 1：数据集准备

### 输入

- 公开论文、仓库和补充材料中的化学组成；
- 对应参考结构；
- 数据来源、版本和原始评价信息。

### 操作

1. 为每个体系分配稳定的 `system_id`。
2. 规范化化学式和元素组成。
3. 验证参考结构的计量组成与登记组成一致。
4. 记录压力条件，正式主 benchmark 仅包含常压任务。
5. 标注生成模型训练集或验证集的重叠风险。
6. 将体系划分为 `smoke`、`pilot` 和 `benchmark` 等用途。
7. 生成数据集 manifest 并运行 Schema 校验。manifest 只记录数据集，不承担通用运行配置的职责。

### 输出

```text
data/benchmark/<dataset>/csv/<level>.csv
data/benchmark/<dataset>/references/<level>/<system_id>.cif
```

只有通过验证的体系才能进入候选生成阶段。

## 5. 阶段 2：生成并冻结候选库

### 输入

- 已验证的数据集 manifest；
- 每个体系的候选数量；
- AIRSS/buildcell 生成参数；
- `VARVOL`、`MINSEP`、`NFORM` 和对称性约束；
- 随机种子策略。

### 操作

1. 对每个体系校验并展开完整生成参数。
2. 调用 AIRSSpy/buildcell 生成随机初始结构。
3. 验证元素计量、晶胞、坐标和最小原子间距。
4. 计算规范化结构哈希并分配 `candidate_id`。
5. 保存实际生成结构及原始 AIRSS 文件。
6. 写入种子、参数、空间群条件和软件版本。
7. 检查候选数是否达到计划数量，汇总生成失败。
8. 生成只读候选 manifest，并计算整体校验和。

### 输出

```text
data/airss_structures/<formula>/<formula>.cell
data/airss_structures/<formula>/generation/<candidate_id>.cell
data/airss_structures/<formula>/generation-orig/<candidate_id>-orig.cell
```

候选库按规范化化学式组织，而不是按参考结构组织。同一化学式对应多个参考多晶型时，只生成一次候选库，评价阶段再与多个参考 CIF 分别匹配。
`generation/` 保存供后端读取的生成结构，`generation-orig/` 保存 AIRSSpy/buildcell 产生的原始结构副本。

生成 API 和 CLI 每次接收一个明确的化学式。批量 CSV 的读取、去重和任务分配由 Slurm 规划器负责；同一化学式
只提交一次，不能让多个生成任务并发写入同一个 `generation/`。

超算单公式任务可使用：

```bash
source /home/taokuijun/.Structure-search/bin/activate
airss-generate --formula <formula> --count 1000 --seed-cell ref_seed.cell
```

该命令把 `--count` 解释为候选库目标总数：完整候选库会跳过，已有但不足的候选库会停止并要求人工检查。

### 冻结规则

- 后端运行时只读候选库；
- 更改生成参数会产生新的 `candidate_set_id`；
- 不能通过重新生成缺失候选来静默修改已开始的正式实验；
- 仅保存随机种子不视为可复现，必须保存实际结构。

## 6. 阶段 3：后端数值一致性验证

### 输入

- 从冻结候选库选出的固定验证子集；
- 相同的 MACE-MPA-0 权重；
- 三个后端参数；
- 能量、力和应力容差。

### 操作

1. 使用 ASE 参考路径计算单点能、力和应力。
2. 使用 torch-sim 和 Symmetrix 计算同一批结构。
3. 比较每原子能量、力 RMSE、最大力误差和应力误差。
4. 对少量结构执行短程及完整弛豫比较。
5. 分别测试 dtype、设备、批量大小和 OpenMP 线程数。
6. 输出容差通过/失败结论，记录所有实际参数。

### 退出条件

三后端在预设容差内一致，或者差异已有明确解释并在实验设计中单独控制。未通过验证的参数组合不得进入正式运行。

## 7. 阶段 4：创建实验

### 输入

- `dataset_id` 和 `candidate_set_id`；
- 后端与势函数参数；
- 分阶段弛豫参数；
- 资源、分片、超时和重试参数；
- 评价参数。

### 操作

1. 严格校验 CLI 或 Python API 接收的全部参数。
2. 展开默认值并保存唯一的完整实验快照。
3. 计算稳定的 `experiment_id`。
4. 将候选展开为阶段任务。
5. 根据原子数和预计成本创建候选分片。
6. 检查是否已有相同实验的有效结果。
7. 生成本地任务或 Slurm job array manifest。

实验身份必须来自输入和规范化参数，不能来自时间戳或 Slurm job ID。

## 8. 阶段 5：分阶段结构弛豫

### 8.1 粗弛豫

对全部有效候选使用较宽松的力阈值和有限步数，目标是消除明显不合理结构并快速获得初步能量排序。

每个任务完成后立即保存：

- 最终结构和可选轨迹；
- 能量、力、应力；
- 优化步数和收敛状态；
- 墙钟时间、CPU/GPU 资源信息；
- 错误分类和日志位置。

弛豫结果按化学式、后端和阶段保存：

```text
data/airss_structures/<formula>/relax/<backend>/<run_id>/
```

实际运行目录按确定性运行标识隔离：

```text
data/airss_structures/<formula>/relax/<backend>/<run_id>/
├── shards/<shard_index>/.working/inputs/
├── shards/<shard_index>/run.json
├── shards/<shard_index>/summary.json
├── .locks/
├── run.json
├── summary.json
├── packed.res
└── <candidate_id>.res
```

`run_id` 由弛豫参数和实际输入结构哈希生成。AP 只读取运行目录中的输入副本，不直接读写冻结的 `generation/`。

### 8.2 粗筛选

按实验参数执行以下一种或多种规则：

- 每个体系保留 Top-k；
- 保留距离最低能一定窗口内的候选；
- 去除无效或极端高能结构；
- 对近似等价结构去重并保留代表结构。

筛选结果必须形成显式 manifest。

### 8.3 中等弛豫

对粗筛选后的候选使用更严格的力阈值，得到适合初步排序和去重的结果。弛豫设置应在所有对比方法间保持一致。

### 8.4 中等筛选

重新排序和去重，只保留低能且独特的候选进入精细阶段。去重参数必须写入实验快照。

### 8.5 精细弛豫

对最终候选使用严格阈值重新弛豫，并重新计算能量、力和应力。精细阶段的最终结构用于正式匹配和 Top-k 判断。

## 9. 任务执行和断点续算

### Slurm 分片

推荐按以下维度组织 job array：

```text
system_id x candidate_shard x backend
```

同一个任务分片内可以包含多个规模相近的结构。torch-sim 后端可以进一步按原子数分桶，减少批处理 padding 和显存浪费。

当前本地实现按不同公式使用 `max_workers` 启动独立 AP 进程；torch-sim 的 `batch_size` 表示单个 AP 进程内的向量化
结构数，两者不能互换。Slurm relaxation 任务按 `(formula, backend, candidate_shard)` 展开；ASE 和 Symmetrix
通过 shard 间多进程并行，torch-sim 同时使用 shard 并行和进程内 batch。完整示例见
`docs/slurm-sharded-relaxation.md`。

### 断点续算

1. 启动任务前查询对应 `run_id`。
2. 若已有完整且校验通过的结果，则跳过。
3. 若同一 shard 已有部分 `.res`，状态标记为 `RETRYABLE`；再次执行相同 `airss-slurm submit` 命令时，
   提交器只选择未运行及可恢复的 shard，并携带 `retry-incomplete`。
4. 续算任务按 candidate ID 检查结果，只把缺失的 `.cell` 放入本次 `inputs/`；已有结果不移动、不覆盖。
5. 上一次的 `run.json`、`summary.json`、`ap.log` 和 `packed.res` 保存到运行目录的 `attempts/`，
   全部补齐后按所有 candidate 重建 `packed.res`。
6. 若旧任务异常停留在 `RUNNING`，检查锁和调度状态后恢复。
7. 不覆盖失败记录；新的尝试关联到同一逻辑任务。

突发中断时，AP 写入 `<run_id>/.working/`，项目只原子发布通过 `TITL` candidate ID、`CELL`、`SFAC` 和
末尾 `END` 校验的 `.res`。relaxation sbatch 在时限前 60 秒请求 `SIGTERM` 预告，worker 将信号转发给 AP
并写入 `INTERRUPTED` summary。对于来不及写 summary 的 SIGKILL、节点故障或掉电，下一次状态检查会扫描
`.working/` 和正式结果；有效 candidate 继续复用，损坏或缺失 candidate 重新计算。详细设计和限制见
`docs/interruption-recovery-design.md`。

每次 attempt 的 summary 记录 `elapsed_seconds`；续算后的 summary 同时记录
`cumulative_elapsed_seconds` 和 `attempt_count`。此外还记录单结构平均墙钟时间、子进程 CPU 时间与核时、
分配核数、CPU 效率、峰值 RSS、批大小、OMP/MKL 线程、输出成功率、重试次数，以及从 AIRSSpy `.res` 的
`REM ML Relax` 元数据提取的收敛率和优化步数统计。`sacct` 仍是 Slurm 作业级资源审计的权威来源。

### 失败处理

至少区分以下类型：

```text
INVALID_STRUCTURE
UNSUPPORTED_ELEMENT
NOT_CONVERGED
NUMERICAL_ERROR
OUT_OF_MEMORY
TIMEOUT
ENVIRONMENT_ERROR
UNKNOWN_ERROR
```

只对预先定义为可恢复的错误允许 `airss-slurm retry` 重提。重试不改变批量大小、精度、优化器或其他科学参数；需要改参时创建新计划。

## 10. 阶段 6：结果收集与质量检查

### 操作

1. 校验所有预期任务都有终态记录。
2. 检查最终结构是否可读取且组成未改变。
3. 检查能量、力、应力中是否存在 NaN 或无穷值。
4. 汇总收敛率、优化步数、重试次数和失败原因。
5. 对不同后端的共同成功样本执行成对比较。
6. 标记不完整体系，禁止将其静默计入正式成功率。

### 输出

- 阶段完成清单；
- 后端运行质量报告；
- 可进入结构评价的结果 manifest。

## 11. 阶段 7：结构去重与参考匹配

### 操作

1. 对最终结构执行统一规范化。
2. 在每个体系内部按能量排序。
3. 使用固定的 `StructureMatcher` 参数进行去重。
4. 将独特候选与参考结构匹配。
5. 使用多组容差执行敏感性检查。
6. 使用多个 `symprec` 分析空间群和对称性稳定性。
7. 保存每次匹配的参数哈希和详细结果。

空间群编号仅作为辅助信息，不作为唯一成功判据。

## 12. 阶段 8：指标计算与公平比较

每个后端和对比方法至少计算：

- Top-1 和 Top-k 目标结构找回率；
- 首次找到目标结构所需候选数量；
- 最低能候选与参考匹配候选的能量差；
- 去重后的有效候选比例；
- 弛豫失败率和原因分布；
- 找回率随候选数量变化的曲线；
- 找回率随墙钟时间、CPU 核时或 GPU 时变化的曲线；
- 后端间能量、结构和收敛结果的一致性。

与生成式 CSP 比较时必须统一或明确控制：

- 化学组成和测试集版本；
- 每个组成的候选数量；
- 后处理势及模型权重；
- 弛豫阶段和收敛阈值；
- 结构匹配与去重参数；
- 总计算预算。

建议同时报告按候选数量和按实际计算成本归一化的结果。

## 13. 阶段 9：报告与归档

每个正式实验应归档：

```text
reports/<experiment_id>/
├── experiment.yaml
├── environment.json
├── candidate_manifest.*
├── run_summary.*
├── failures.*
├── matches.*
├── metrics.*
├── tables/
└── figures/
```

报告必须能够追溯到候选库、参考结构、完整实验快照、势函数校验和、软件版本和原始运行结果。

## 14. 当前弛豫 CLI

安装当前项目后可使用 `airss-relax` 调用 AP。运行前必须激活包含 AP 和计算后端的环境：

```bash
source /home/taokuijun/.Structure-search/bin/activate
python -m pip install -e .

airss-relax \
  --formula Si
```

默认使用 CPU torch-sim 内置预设。使用 `--backend ase` 或 `--backend symmetrix` 可选择另外两个预设，显式传入的
calculator 和弛豫参数优先于预设。

`airss-relax` 不直接读取 benchmark CSV；批量任务由 Slurm 规划器展开后，通过 `--formula` 逐项调用。
`--max-workers` 仍可用于一次命令中的公式级并发，但 Slurm job array 应让每个任务只负责自己的公式或结构分片。
第一阶段仅映射 AP 已公开参数；Symmetrix 的 `streamed_edges`、`sobek_jit` 等高级 calculator 参数尚不能通过该 CLI 设置。

## 15. 最小实现路径

为降低初期复杂度，建议依次完成：

1. 单个小体系的 AIRSSpy 候选生成；
2. 冻结候选文件和 manifest；
3. ASE + MACE 单后端弛豫；
4. Pymatgen 结构匹配和最小结果报告；
5. 任务状态、断点续算和失败记录；
6. torch-sim 与 Symmetrix 后端契约；
7. 三后端数值一致性测试；
8. 分阶段弛豫和 Slurm job array；
9. 正式测试集及生成式 CSP 公平比较。

在最小闭环验证通过前，不应提前运行大规模候选搜索。
