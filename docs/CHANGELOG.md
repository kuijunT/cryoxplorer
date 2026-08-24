# Changelog

本文档记录 AIRSS Benchmark 仓库中面向用户和研究流程的重要变更。

格式参考 [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)。项目尚未发布正式版本，开发阶段的修改先记录在 `Unreleased` 下；发布时再将相关内容移动到带日期的版本章节。

## [Unreleased]

### Added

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
