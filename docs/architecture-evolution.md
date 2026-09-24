# Architecture Evolution（项目架构演化）

本文档是项目架构的长期知识库。它描述当前有效的边界，同时保留会影响后续设计判断的演化原因。具体命令和现场证据见 `architecture.md`、`workflow.md`、`基于 CSV 的 Slurm 任务管理方案.md`、`slurm-sharded-relaxation.md` 及 `run-*.md`。

## 当前架构基线

CryoXplorer 当前建立可复现的 AIRSS 随机结构搜索基线：候选只生成一次，冻结后由多个后端在相同输入上弛豫，再由统一评价管线比较。主数据流为：

```text
benchmark CSV/manifest
  -> datasets（规范化、校验、来源）
  -> generation（AIRSSpy/buildcell）
  -> 冻结 generation/*.cell
  -> relaxation（AP 薄封装）
       -> torch-sim / ASE / Symmetrix
  -> .res + run.json + summary.json + ap.log
  -> validation/evaluation/reporting
```

核心不变量：

- 生成与弛豫解耦；后端不能在运行时重新生成随机候选。
- AP 是后端统一入口，项目层负责参数映射、隔离工作目录、并发和输出完整性，不重新实现 calculator。
- 评价只读取已保存结果；调整匹配阈值或统计方法不应触发重新弛豫。
- 科学参数显式传入并写入快照；`run_id`/`experiment_id` 由规范化参数和输入哈希确定，而不是时间戳或 Slurm job ID。
- 原始候选和已发布结果不可覆盖。完整结果可重入跳过，不完整结果必须显式归档后重试。

## 模块与依赖边界

```text
datasets -> generation -> relaxation -> validation/evaluation -> reporting
                                      \
                                       -> AP executable
Slurm 只调用 CLI，不被业务模块反向依赖。
```

公共命令统一为 `cryox benchmark/generate/relax/select/match/slurm`，Python 包名为 `cryoxplorer`。各模块保留
独立的 `cli.py` 参数解析器，顶层 `cryoxplorer.cli` 只分发子命令，不复制业务参数或工作流逻辑。

| 模块 | 稳定职责 | 不应承担的职责 |
| --- | --- | --- |
| `datasets` | CSV/manifest 读取、化学式规范化、参考结构和来源校验 | 生成、弛豫、通用运行配置 |
| `generation` | AIRSSpy/buildcell 调用、候选校验、结构哈希、原始副本 | 读取 benchmark CSV 或后端计算 |
| `relaxation` | 构造 `ap run relax`、公式/分片并发、锁、结果校验、重试 | 重新实现 torch-sim/ASE/Symmetrix |
| `validation` | 后端能量/力/应力及弛豫一致性门槛 | 正式结果评价或调度 |
| `evaluation` | 规范化、去重、StructureMatcher、匹配报告和可选命中结构归档 | AP/calculator 调用 |
| `reporting` | 机器可读和论文报告、成本及失败统计 | 改写原始结果 |
| `slurm` | 计划、array 提交、状态合并、稀疏重试 | 科学参数决策和结果删除 |

## 数据与目录拓扑

```text
data/benchmark/<dataset>/{csv/,references/}
data/airss_structures/<formula>/
  ├── <formula>.cell
  ├── generation/<candidate_id>.cell
  ├── generation-orig/<candidate_id>-orig.cell
  └── relax/<backend>/<run_id>/
      ├── shards/<index>/{chunks/<chunk>/{.working/,run.json,summary.json,ap.log},run.json,summary.json}
      ├── <candidate_id>.res
      ├── packed.res
      ├── run.json
      └── summary.json
reports/<experiment_id>/
reports/<matching-output-stem>_structures/<formula>/<candidate>.res
reports/matching/{success.csv,fail.csv}
reports/slurm/<plan_id>/{plan.json,tasks.tsv,state.json,submissions/,scripts/,logs/}
```

同一规范化化学式的多个参考多晶型共享一份候选库，通过不同 `system_id` 在评价阶段分别匹配。`generation/` 是后端输入，`generation-orig/` 保存 AIRSS 原始副本。大型模型、轨迹和结果不提交 Git，只保留 manifest、校验和及小型 fixture。

## 调度与并发模型

Slurm 计划从一个或多个 CSV 规范化去重，计划生成后不再重读源 CSV。generation 任务按唯一化学式；当前 relaxation 任务按 `(formula, backend, candidate_shard)`，通过每后端 TSV 展开。`torch-sim` 的 `batch_size` 是单个 AP 进程内批大小，`process_chunk_size` 是一个 shard 内短 AP 进程处理的结构数；array 并发是进程级并行，二者不可混用。

状态判断优先级为“完整科学输出 > 活跃 Slurm 状态 > Slurm 终态 > 本地计划状态”。`COMPLETED` 但共享文件尚未可见时先标记 `UNKNOWN` 并等待；只有完整 `.res`/summary 才算 `SUCCEEDED`。计划 Schema 2 将 relaxation 从公式级任务升级为 `(formula, backend, shard)`；旧 Schema 1 计划需重新 `plan`，候选和已有结果可复用。

计划层状态为 `PLANNED`、`PENDING`、`RUNNING`、`SUCCEEDED`、`RETRYABLE`、`FAILED`、`BLOCKED`、`CANCELLED`、`UNKNOWN`；弛豫结果另记录 `CONVERGED`、`NOT_CONVERGED`、`INVALID_STRUCTURE`、`UNSUPPORTED_ELEMENT` 和 `NUMERICAL_ERROR` 等科学状态。调度状态不能覆盖结果完整性结论。

## 可靠性设计

- generation 使用同文件系统 staging 和原子发布；不完整目标目录标记 `BLOCKED`，不自动合并。
- relaxation 每个 shard 使用独立工作区、文件锁和原子结果发布；`.res` 必须通过 `TITL`、`CELL`、`SFAC`、末尾 `END` 最低校验。
- 中断前 60 秒发送 `SIGTERM`；worker 转发给 AP，发布完整结果并写 `INTERRUPTED`。无 summary 时通过 `.working/` 和 `run.json=RUNNING` 恢复为 `RETRYABLE`。
- `summary.json`/`run.json` 记录当前 attempt 墙钟、累计墙钟和 attempt 数；CPU 时间和峰值内存以 Slurm `sacct` 为审计依据。
- 每个 Slurm array element 对 AP 使用精确的 `<SLURM_ARRAY_JOB_ID>_<SLURM_ARRAY_TASK_ID>`；Symmetrix 使用独立缓存和节点本地 JIT 目录，避免共享 NFS 竞态。
- `process_chunk_size>=1` 时，一个 formula 仍只占一个 Slurm shard，但 runner 将 shard 拆为短 AP 子进程；每个 chunk
  校验并发布结果后才进入下一个 chunk，避免长任务驻留内存持续增长。默认值1表示单结构 AP；更大的值需通过 pilot
  验证内存上限。

## 演化时间线与决策影响

| 阶段 | 架构变化 | 原因与影响 |
| --- | --- | --- |
| 初始设计 | 建立 `datasets/generation/relaxation/validation/evaluation/reporting` 边界和候选冻结原则 | 先保证公平比较与可复现，避免后端差异混入随机采样 |
| 数据层收敛 | benchmark CSV/参考 CIF 集中于 `data/benchmark/<dataset>`；AIRSS 数据按公式集中于 `data/airss_structures/<formula>`；移除独立 `configs/` | 减少重复清单和配置漂移；参数改由 CLI/API 显式快照 |
| AP 薄封装 | 移除空的 `backends`、`store`、`orchestration` 层，统一经 AP 调用三后端 | 降低适配层维护成本；未公开 AP 参数不得静默传入 |
| Slurm 首版 | 从 CSV 计划、array、状态合并和安全 retry 开始，结果文件是科学真相源 | 轻量、可重连、不引入数据库或常驻服务 |
| 分片化（Schema 2） | relaxation 任务改为 `(formula, backend, shard)`，新增 per-backend TSV、shard 锁和汇总 | 让 1000 候选可并行且只重提缺失 shard；旧计划需重建 |
| 恢复能力 | 从公式级不完整重跑升级为 candidate 级续算；`.working/`、原子发布、attempt 归档和中断信号 | 中断不丢失已完成结果，完整 candidate 不重复计算 |
| 资源与环境硬化 | 线程上限、精确 array ID、提交时 `--exclude`、本地模型预检、共享 FS 可见性等待 | 把节点、动态库、外网和 NFS 问题从科学失败中隔离出来 |
| 后端运行时适配 | Symmetrix 使用真实 `MACEField`、节点本地 JIT/缓存；torch-sim 使用显式本地 MACE 模型路径 | 计算节点无外网且共享 NFS 不支持原子 rename 时仍可复现运行 |
| 长 shard 内存隔离 | 新增后端级 `process_chunk_size`；一个 formula task 可按短 AP chunk 逐步发布结果 | 保留 formula 级并发和小 array 数量，同时限制 Symmetrix 长进程的驻留内存；默认值1为单结构短进程 |
| 低能结构筛选 | `evaluation` 从完整 run 的收敛 `.res` 中按每原子焓排序 | 不同公式单元数的候选可公平比较；失败结构和未完成运行不能进入后续评价 |
| 匹配结构归档 | `cryox match` 在生成匹配 CSV 后按 formula 复制命中候选，并写入 `saved_candidate_path` | 归档分析工件而不改写原始弛豫结果；可用 `--no-save-structures` 关闭 |
| 匹配结果分组 | `cryox match` 按 `(formula, reference_path)` 聚合 Top-N 结果，写入 `success.csv` 或 `fail.csv` | 保留候选级原始报告，同时提供 reference structure 级成功率统计；分组文件增加 `status` |
| CryoXplorer 命名迁移 | 发行名和 Python 包名统一为 `cryoxplorer`，公共 CLI 收敛为 `cryox` 子命令 | 旧包名与六个旧 CLI 不再注册；业务模块和数据布局保持不变 |

## 设计边界和未来扩展

新增后端只扩展 AP calculator 校验/参数映射；新增 CSP 方法应转换到相同候选布局并复用弛豫与评价。新增数据集、势函数或调度器不能改变既有候选和结果的身份规则。当前仍不做通用 DAG、数据库、动态资源估算、自动修改科学参数或自动删除/取消任务。
