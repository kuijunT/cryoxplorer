# Changelog

本文档记录 AIRSS Benchmark 仓库中面向用户和研究流程的重要变更。

格式参考 [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)。项目尚未发布正式版本，开发阶段的修改先记录在
`Unreleased` 下；发布时再将相关内容移动到带日期的版本章节。

## [Unreleased]

### Changed

- `airss-match` 在保留原始结果 CSV 的同时，按 `(formula, reference_path)` 将 Top-N 结果写入同目录的
  `success.csv` 或 `fail.csv`；分组文件新增 `status` 字段。
- `airss-match` 默认归档匹配成功的候选 `.res` 文件，并在结果 CSV 新增 `saved_candidate_path`；使用
  `--no-save-structures` 可关闭结构复制，原始弛豫结果不受修改。
- Slurm plans accept repeatable `--pressure-gpa BACKEND=GPA` overrides and record the selected pressure in each backend's
  immutable relaxation configuration.
- Relaxation now keeps only each candidate's `.res` file by default and removes `.extxyz`, `.traj`, and the completed
  working-input copy. Pass `airss-relax --keep` to retain all per-structure artifacts for diagnostics.
- Slurm plan Schema 升级到版本 2；relaxation 从公式级 array task 改为
  `(formula, backend, candidate shard)`，旧 Schema 1 计划需要重新执行 `airss-slurm plan`，已有候选和结果无需删除。
- CPU torch-sim 默认 `batch_size` 从 1 调整为 4，默认每个后端 `shard_size=100`；ASE 和 Symmetrix
  保持 `batch_size=1`，通过多个 shard task 并行。
- 根据 L1 Slurm 资源标定结果，将 `torch_sim`、ASE 和 Symmetrix 的默认 OMP 线程数由 4 调整为 1；三后端保持
  相同 CPU 条件，通过增加数组并发提高总吞吐，避免单任务低效占用多核。

### Fixed

- 修复 Symmetrix 多个 Slurm shard 共用 `AIRSSPY_SYMMETRIX_CACHE` 时的缓存竞争：array worker 现在使用
  `<array_job_id>_<task_id>` 独立缓存目录，避免 AP 返回 0 但单个候选结果缺失；计划 `dcfa176b8cafb0fd`
  的 6 个缺失任务经定向重试后全部完成，三后端最终均为 200/200。
- Slurm relaxation pilot 定位到 `cn07` 的节点级 PyTorch 初始化异常：同一环境在 `cn05`/`cn06` 上
  `import torch` 约需 1.4–1.5 秒，在 `cn07` 上超过 15 秒未完成；新增提交参数 `--exclude`，将其原样写入
  submission JSON 并传递为 `sbatch --exclude=<nodes>`。排除 `cn07` 后，原卡滞的 6 个单结构诊断任务均在
  23–42 秒内完成，主计划缺失的 10 结构 shard 也恢复为 10/10。
- 完成修改后的实际 Slurm 冒烟验证：LaDy 生成 2/2，torch-sim、ASE、Symmetrix 均弛豫 2/2；正式结果
  原子发布、耗时字段和完整任务重复提交跳过均符合预期。
- relaxation 的 summary/run record 新增本次 attempt 墙钟时间、同一 `run_id` 的累计墙钟时间和 attempt
  数量；旧 attempt 自动由起止时间回算，正常完成、中断和续算使用同一记录方式。
- relaxation 支持突发中断恢复：AP attempt 先写 `.working/`，完整 `.res` 校验后原子发布；worker 捕获并转发
  `SIGTERM`/`SIGINT`、写入 `INTERRUPTED` 快照，无 summary 时也能扫描恢复；Slurm 在时限前 60 秒预告
  `SIGTERM`。损坏结果归档后重算，完整结果不重复计算。
- relaxation 新增 candidate 级断点续算：部分运行重提时只计算缺失结构，保留已有 `.res` 和历次元数据；
  相同 `airss-slurm submit` 命令会识别 `RETRYABLE` 部分结果并自动提交续算，完整运行继续直接跳过。
- 三后端对比预设统一使用 `data/model/2023-12-03-mace-128-L1_epoch-199.model`、1 个 OpenMP
  线程和单线程 MKL；torch-sim 使用 `batch_size=1`，确保小批量基准的模型、并行资源与工作量一致。
- Symmetrix 恢复直接调用 `ap`，删除将普通 `ScaleShiftMACE` 临时伪装为 `MACEField` 的兼容入口；
  当前环境改用 mdi-group/mace-field 提供真实的 `MACEField`，并已验证普通 `.model` 可自动转换。
- relaxation 在 Slurm job array 的主 ID 元素上会向 AP 传递精确的 `<array_job_id>_<task_id>`，
  避免 AP 将 array 主记录误当作当前任务、以成功退出码提前结束且不生成任何弛豫结果。
- Slurm 为 generation 和所有 relaxation 脚本统一限制 CPU 线程：OpenMP 不超过
  `SLURM_CPUS_PER_TASK`，MKL、OpenBLAS 与 NumExpr 固定为单线程；任务日志同时记录线程设置和
  Linux CPU 允许列表，降低底层数值库线程超额占用计算节点的风险。
- generation 在 Slurm job array 的主 ID 元素上会将精确的 array element ID 传给 AP，避免 AIRSSpy
  误读已结束任务的 `EndTime` 后以成功退出码生成零个候选。
- 候选数不足时在错误中保留非空 AP 标准输出，便于诊断底层生成失败。
- torch-sim 内置预设改为显式的本地 MACE-MPA-0 模型路径，并在启动 AP 前检查模型文件，
  避免无外网的计算节点在运行时尝试下载。
- Slurm 已 `COMPLETED` 但共享文件系统尚未显示完整输出时，状态监控先等待30秒，
  避免将紧接着完成的科学输出瞬时误报为失败。

### Added

- `airss-match` 新增 `--success-output` 和 `--fail-output`，可自定义 success/fail 分组 CSV 的输出路径。
- `airss-match` 新增 `--save-structures/--no-save-structures` 和 `--structures-output-dir`，支持将命中的候选按
  formula 分目录保存，并通过 CSV 路径字段追溯保存副本。
- `airss-slurm plan` 新增 `--process-chunk-size BACKEND=N`；relaxation runner 可在一个 formula shard 内回收 AP
  进程并逐 chunk 发布已验证结果，降低长 Symmetrix shard 的驻留内存。

- `airss-slurm plan` 新增 `--omp-threads BACKEND=N`，可把每个后端的 OpenMP 线程数固化到计划和
  relaxation `run_id`；Slurm submit/retry 新增 `--exclude NODELIST`，用于临时避开已确认异常的计算节点。
- 新增三节点 torch/torch-sim 初始化探针和单候选隔离诊断流程；相关提交参数、节点、array index、重试次数
  和完整 `sbatch` 命令均保存在 `reports/slurm/<plan_id>/submissions/*.json`。
- 新增 per-backend relaxation task TSV、shard 级文件锁、独立工作目录、原子结果发布和公式级最终汇总；失败重试
  只重提缺失 shard，完整 shard 不重复计算。
- `airss-slurm plan` 新增重复参数 `--shard-size BACKEND=N` 和 `--batch-size BACKEND=N`；relaxation
  submit/retry 新增 `--all-backends` 与 `--backend-concurrency BACKEND=N`，可一次提交三个独立后端 array。
- 新增 `docs/slurm-sharded-relaxation.md`，提供 20 formula、三后端分片并行的完整命令、目录和恢复示例。
- relaxation 的 `summary.json` 新增单结构平均墙钟时间、CPU 时间/核时/效率、峰值 RSS、批大小、线程数、
  成功率、收敛率、优化步数统计和重试次数；GPU 指标暂不采集。
- 按推荐架构创建源码包、工作流、测试、数据和报告目录骨架，暂不包含程序实现。
- 新增程序架构文档，定义项目目标、架构原则、模块边界、核心数据模型、任务状态、参数溯源、测试策略和扩展方式。
- 新增运行流程文档，描述从环境准备、数据集登记和候选冻结，到三后端弛豫、结构评价、报告归档的完整流程。
- 新增变更日志，作为后续代码、配置、数据 Schema 和实验流程变更的统一记录入口。
- 新增 `bbm` 命令，支持从 Materials Project 或本地 CSV 构建采用相同评分与抽样方法的结构 benchmark。
- 新增 AIRSS 最小候选生成流程：复制参考 seed，并通过 `ap --build-only` 按单个化学式生成结构。
- 新增 `airss-relax` 命令和 Python API，通过 `ap run relax` 对冻结候选执行 torch-sim、ASE 或 Symmetrix 弛豫。
- 新增确定性弛豫 `run_id`、输入结构哈希、运行参数与环境快照、AP 日志及输出完整性汇总。
- 新增 `get_relaxation_config()`，为 Python API 和 CLI 统一提供 torch-sim、ASE 与 Symmetrix 内置预设。
- 新增 `airss-generate` 单公式 CLI，供 Slurm array 生成冻结候选库，并保护已有完整或部分候选目录。
- 新增 `airss-slurm plan/status/submit/watch/worker`，支持 CSV 去重计划、job array 脚本、
  `sbatch --parsable` 提交、submission 快照以及 `squeue`/`sacct` 状态监控。
- Slurm 任务状态同时校验本地科学输出；对缺少预期产物的 `COMPLETED` 作业不误报为成功。
- 新增 `airss-slurm retry`，仅对 Slurm 可恢复状态生成有次数上限的稀疏 retry array，
  OOM、超时和普通程序失败不自动重提。
- generation worker 新增同文件系统 staging 和原子发布；重试前保留失败 staging。
- relaxation 新增显式 `--retry-incomplete`，在相同参数重跑前归档不完整 `run_id` 目录。
- Slurm 提交、状态写入和公式级 worker 新增文件锁，防止重复提交和并发写入。

### Changed

- 精简架构，移除独立的 `configs/` 分层与空配置模块；运行参数改为由 CLI 或 Python API 显式传入，并在创建实验时保存完整快照。
- 精简 Materials Project benchmark CSV 输出字段为材料 ID、约简化学式、CIF 字符串和数据来源，并移除 Robocrys 描述的二次下载及额外元数据 CSV。
- Materials Project benchmark 的候选池改为 Summary API 中全部未弃用材料，不再限定为具有 Robocrys 描述的材料。
- 将 benchmark 获取、分析、抽样和导出逻辑从 `scripts/` 迁移至 `airss_benchmark.datasets`；原脚本保留为兼容入口。
- Materials Project API Key 改为读取 `MP_API_KEY` 环境变量，不再硬编码在源码中。
- 重组 `data/`：benchmark CSV 与参考结构集中到 `data/benchmark/<dataset>/`，AIRSS 搜索和弛豫数据按化学式集中到 `data/airss_structures/<formula>/`。
- `bbm` 默认输出调整为 `data/benchmark/<dataset>/{csv/,references/}`，不再生成重复的 `systems.csv` 总清单。
- Benchmark 参考 CIF 按难度等级写入 `references/<level>/`，与 `csv/<level>.csv` 一一对应。
- AIRSS 候选生成不再删除 `*-orig.cell`，而是将其保存到对应化学式的 `generation-orig/` 目录。
- 弛豫架构改为 AP 薄封装，移除空的 `backends`、`store` 和 `orchestration` 源码目录。
- 弛豫并行区分 torch-sim 的进程内 `batch_size` 与公式级 AP 进程数 `max_workers`。
- 移除不影响 AP 计算的 `stage` 参数，弛豫条件直接由 `fmax`、最大迭代数等参数确定。
- `airss-relax` 默认使用 CPU torch-sim 预设，不再要求显式传入 `--backend` 和 `--calculator`；显式参数仍可覆盖预设。

### Removed

- 移除 generation 和 relaxation 的 CSV 批处理 API，并移除 `airss-relax --csv`；benchmark CSV 将由 Slurm
  规划器读取和展开，底层生成与弛豫接口只执行显式任务。

## 变更记录规范

每次影响程序行为、数据兼容性、实验可复现性或用户操作方式的修改，都应更新 `Unreleased`。按需使用以下分类：

- `Added`：新增功能、模块、命令或文档；
- `Changed`：已有行为、配置或接口发生变化；
- `Deprecated`：仍可使用但计划移除的功能；
- `Removed`：被移除的功能、参数或数据格式；
- `Fixed`：缺陷、数值问题或流程问题修复；
- `Security`：安全相关修改。

仅格式化、注释修正等不影响行为的内部调整，可以不单独记录。若变更会导致旧配置、候选库或结果文件无法直接使用，必须明确说明迁移方法和受影响的 Schema 版本。
