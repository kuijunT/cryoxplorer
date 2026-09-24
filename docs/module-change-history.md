# Module Change History（模块变更记录）

本文件按模块记录对后续开发有影响的变更。日期以现有运行记录和 changelog 为准；更细的用户可见条目仍见 `CHANGELOG.md`。

## 2026-08：基线模块与数据契约

### datasets / benchmark

- Materials Project 获取、分析、抽样和导出迁入 `airss_benchmark.datasets`，旧 `scripts/` 仅作兼容入口。
- CSV 精简为材料 ID、约简化学式、CIF 和来源；候选池改为 Summary API 中全部未弃用材料；API key 改读 `MP_API_KEY`。
- benchmark 输出统一为 `data/benchmark/<dataset>/{csv/,references/}`，CSV level 与参考 CIF 目录一一对应。

**影响**：下游按规范化 formula 去重；不再依赖 Robocrys 二次下载或重复总清单。旧脚本仍可调用，但新代码应使用 datasets API。

### generation

- 新增 `bbm`、`airss-generate` 和单公式 Python API；通过 `ap --build-only` 生成冻结候选。
- 候选保存到 `generation/`，原始 `*-orig.cell` 保存到 `generation-orig/`；输出数量、结构可读性、组成和哈希均校验。
- generation API 不再接收批量 CSV；批量读取、去重和任务分配由 Slurm planner 完成。

**影响**：同一 formula 只生成一份候选库；完整库跳过，不足库不会静默追加，正式实验依赖实际结构而非随机种子 alone。

### relaxation / AP boundary

- 新增 `airss-relax`、`get_relaxation_config()` 和 torch-sim、ASE、Symmetrix 预设；统一调用 `ap run relax`。
- 移除空 `backends`、`store`、`orchestration` 目录和无效 `stage` 参数；`fmax`、最大步数等直接表达弛豫条件。
- `batch_size`（torch-sim 进程内批处理）与 `max_workers`（公式级 AP 并行）分离；默认 CPU torch-sim，可由 CLI/API 显式覆盖。
- 支持重复的 `--pressure-gpa BACKEND=GPA` 覆盖，并将每后端压力写入不可变 relaxation 配置；默认结果只保留 `.res`，`--keep` 才保留诊断工件。

**影响**：calculator 仅接受 AP 已公开参数；`run_id` 绑定输入哈希和完整配置，旧 CSV 批处理接口/`airss-relax --csv` 移除。

## 2026-08 至 2026-09：Slurm 管理层

### slurm/plan.py、scheduler.py、status.py、worker.py

- 新增 `airss-slurm plan/status/submit/watch/worker/retry`；CSV 去重生成不可变 `plan.json`、`tasks.tsv`，submission 保存完整 `sbatch` 参数和 job/array ID。
- 状态同时合并 `squeue`/`sacct` 与本地科学输出；支持稀疏 retry、最大重试次数、锁和 generation staging 原子发布。
- 从公式级 relaxation 任务升级为 Schema 2 的 `(formula, backend, candidate_shard)`，新增每后端任务 TSV、分片锁、独立工作目录和公式级最终汇总；新增 `--shard-size`、`--batch-size`、`--all-backends`、后端并发控制。
- 新增 `--omp-threads BACKEND=N` 和提交级 `--exclude NODELIST`；线程设置、允许 CPU 列表、排除节点和完整 sbatch 命令写入日志/快照。

**影响/迁移**：旧 Schema 1 计划需重新执行 `airss-slurm plan`；已有候选和结果不必删除。资源选项不改变科学 `plan_id`，但必须进入 submission 快照。

## 2026-08 至 2026-09：可靠性与结果模型

### relaxation/runner.py、locking.py

- 新增 candidate 级断点续算：完整 `.res` 跳过，缺失 candidate 单独补算；attempt、累计墙钟、峰值 RSS、CPU/核时、成功率和收敛统计写入 summary。
- 引入 `.working/` → 校验 → 原子发布；损坏结果隔离到 `invalid-results/`，旧 attempt、日志和 summary 归档，不覆盖失败证据。
- worker 捕获并转发 `SIGTERM/SIGINT`，Slurm 在时限前 60 秒预告；无 summary 的异常中断也能从文件状态恢复为 `RETRYABLE`。
- 生成和弛豫脚本统一限制 OpenMP/MKL/OpenBLAS/NumExpr 线程；AP array 子进程使用精确 array element ID。

**影响**：重复 submit 不会重算完整结果；中断恢复不改变科学 `run_id`，但每次 attempt 可独立审计。CPU 资源以 `sacct` 为准，summary 墙钟字段不等同 CPU 时间。

## 2026-09：后端与运行时适配

### relaxation/config.py、Symmetrix integration

- torch-sim 内置模型从联网别名改为显式本地 MACE-MPA-0 路径，并在启动前检查文件。
- Symmetrix 恢复改用真实 `MACEField`；为兼容 torch-sim 0.6.1 补入官方 MACE v0.3.16 `mace_torchsim` 入口，并对分支缺少的 `PolarMACE` 做安全回退。
- Symmetrix Slurm worker 为每个 array element 设置独立 AIRSSpy cache，并把 execution JIT 放到节点本地临时目录；结果、模型和源代码仍在共享存储。

**影响**：计算节点不需要外网；共享 NFS 不满足 JIT 原子 rename 时仍可运行。环境/模型变化会改变配置快照并生成新 plan/run，不篡改旧失败尝试。

## 2026-09-01：规模运行反馈

### 运行形状与资源默认值

- L1 三后端小规模验证完成：四个 formula、每后端 100 个候选、50 个 shard，三后端最终均 4/4 体系成功；发现并修复 cn07 Python 启动、Symmetrix NFS JIT、跨节点汇总可见性问题。
- 45 formula × 1000 候选 Symmetrix 运行暴露 8 GiB OOM；保留有效部分结果，后续采用短 chunk/pilot 测量而非简单扩大 array 数量。
- 资源标定后默认每后端 OMP 线程由 4 调为 1；CPU torch-sim 默认 `batch_size=4`、`shard_size=100`，ASE/Symmetrix 保持 `batch_size=1` 并用更多 shard 并行。
- relaxation 默认只保留 `.res`；需要诊断时使用 `airss-relax --keep` 保留 `.extxyz`、`.traj` 和 working input 副本。

**影响**：默认设置追求单核吞吐和可控驻留内存；正式大规模运行必须先做小规模资源标定，并以 `MaxRSS`、墙钟和完整性指标共同验收。

## 2026-09-13：Symmetrix 长 shard 内存隔离

### relaxation/config.py、slurm/plan.py、relaxation/runner.py

- 新增后端级 `process_chunk_size` 计划参数，默认值为1；任意正整数都通过 chunk runner 控制单个 AP 进程的结构数。
- 当设置为10时，一个 formula 仍对应一个 Slurm task；runner 将1000结构拆为短 AP chunk，逐 chunk 写入独立目录并发布已验证结果。
- 新增 chunk summary/run record；顶层 shard/公式汇总继续沿用现有结果校验、锁和原子发布路径。
- `airss-slurm plan` 新增 `--process-chunk-size BACKEND=N`，参数写入不可变 plan 和 relaxation run ID。

**原因**：2026-09-01 的45个1000结构 Symmetrix task全部达到8 GiB cgroup上限并被 OOM killer 终止；直接减少 shard 会产生过多 array element。

**影响与迁移**：旧计划默认 `process_chunk_size=1`，现在会按单结构短进程执行；新的大规模 Symmetrix 计划应显式设置为
合适的 chunk 值，并先进行小规模 MaxRSS pilot。

**验证**：新增配置、计划、chunk 发布和聚合测试；`pytest -q tests/unit` 结果为69 passed。

### 运行验证：plan `37bc0a265a922863` / Slurm `567110`

- `process_chunk_size=10`、6 GiB、2 CPU 的正式 pilot 已结束：40/45 formula 完整，5/45 formula 因 OOM 部分完成。
- 总计产出 42,212 个有效 `.res`；`PaO`、`SmFe5`、`DyCu`、`Ti2Cd`、`PrC2` 的部分结果保留在原 run 目录。
- 结论：chunk 回收显著降低了大多数任务的驻留内存，但10并非所有化学式的安全值；后续需按 formula 选择更小 chunk 或更高内存。
- 8 GiB 定向 retry（job `567550`）仅补齐了 `Ti2Cd`；`PaO`、`DyCu`、`PrC2`、`SmFe5` 仍因 OOM 部分完成，后续需
  进一步缩小 chunk，而不是重跑已完成的 formula。
- chunk=5 定向 retry（job `568316`）复用 1,562 个已验证结果后仍全部 OOM，确认这四个 formula 在 8 GiB 下需要
  单结构 chunk；新计划 `b4c1f15c31cc657d` 及迁移清单保留完整审计记录。
- chunk=1 定向 retry（job `568467`）验证单结构 AP 后四个 formula 仍在首个缺失 candidate 上 OOM；后续应转向更大内存
  或 candidate 级诊断，不能再通过减小 chunk 解决。
- 12 GiB retry（job `568631`）实际获得每 task 4 CPU，但四个单结构任务仍达到约12.58 GiB并 OOM；CPU 数不是当前瓶颈。

## 2026-09-14：弛豫失败结构归档

### relaxation/runner.py、tests/unit/test_relaxation_runner.py

- 新增 run 级 `fail/` 目录；明确写入 `REM ML Relax converged False` 的 `.res` 会从正常结果目录移入其中，并同时复制原始 `.cell`。
- 单结构 AP 日志出现 `ComplexWarning`、非有限 FIRE 数值、每原子能量超过 `1e6 eV/atom` 或最大力超过 `1e6 eV/Angstrom`
  时，也会将输入结构归档到 `fail/`。
- 已分类失败结构不再阻塞后续 chunk；汇总记录 `failed_count` 和 `failed_candidate_ids`，仅剩有效 `.res` 的结构参与 `packed.res`。
- 原始 `generation/` 候选不会移动；失败结构在 shard 目录分类后复制到 formula 级 `fail/`，便于统一查看。

**影响**：失败结构不再作为“缺失输出”无限重试；run 可以在所有 candidate 已成功或已归档时完成，同时保留有效结果和失败输入。

**验证**：新增非收敛与数值发散 fake-AP 测试；relaxation runner 测试17 passed，完整测试70 passed。

## 2026-09-14：低能结构筛选

### evaluation/selection.py、evaluation/__init__.py

- 新增 `select_lowest_energy_structures(formula, n, structures_root, backend, run_id=None)`，从一个完整弛豫 run
  返回指定数量的最低能结构。
- 读取 AIRSS `.res` 的 `TITL` 焓值和原子数，使用每原子焓升序排列；相同数值按 candidate ID 稳定排序。
- 排除 `packed.res`、`fail/` 已归档候选、明确未收敛结果、非有限焓和无法解析的结果。
- 未指定 `run_id` 时选择最近更新的完整 run；指定 run 必须存在且 `summary.json` 状态为 `COMPLETE`。
- 有效收敛结构少于 `n` 时明确报错，避免下游误以为取得了完整目标数量。

**影响**：筛选是只读操作，不修改原始 `.res` 或弛豫汇总；返回对象保留候选 ID、路径、总焓、原子数和每原子焓，
可供后续去重、结构匹配和报告模块复用。

**验证**：新增每原子排序、失败排除、最新完整 run 选择、数量校验和未完成 run 拒绝测试。

## 2026-09-18：匹配结果结构保存

### evaluation/matching.py、evaluation/matching_cli.py、evaluation/__init__.py

- 保留原有 `airss-match` 匹配判定和 CSV 字段，并新增 `saved_candidate_path` 字段记录复制后的候选结构路径。
- 新增 `save_matched_structures()`；默认只复制 `is_match=True` 的候选 `.res` 文件，按
  `<output-stem>_structures/<formula>/<candidate-file>` 组织，避免不同 formula 的候选文件重名。
- `airss-match` 新增 `--save-structures/--no-save-structures`，默认开启；新增
  `--structures-output-dir PATH` 覆盖默认保存目录。
- 保存操作具有幂等性：目标文件不存在时复制；目标存在且内容相同则复用；内容不同时报错，避免静默覆盖分析工件。

### 原因

- 匹配 CSV 只记录候选原始路径，不便于归档命中的低能结构；需要在不改变 `StructureMatcher`、候选排序和容差逻辑的情况下增加可追溯的结构工件。

### 影响与迁移

- 现有匹配命令仍可直接运行，但默认会额外生成结构保存目录；使用 `--no-save-structures` 可恢复仅输出 CSV 的行为。
- 下游读取旧 CSV 时可忽略新增的 `saved_candidate_path` 列；新分析应优先使用该列定位归档副本，而不是依赖默认目录命名。
- 原始弛豫 run 目录和 `.res` 文件不修改；只读匹配流程新增复制输出。

### 验证

- `tests/unit/test_matching.py` 覆盖成功候选复制、失败候选不复制和 CSV 路径记录。
- `tests/unit/test_matching_cli.py` 覆盖默认开启、`--no-save-structures` 关闭及自定义保存目录参数。
- matching、matching CLI 和 MP 参考结构相关测试共 `20 passed`。

## 2026-09-21：匹配结果按 reference structure 分组输出

### evaluation/matching.py、evaluation/matching_cli.py

- 保留原始匹配结果 CSV，同时新增同目录的 `success.csv` 和 `fail.csv`；两个文件沿用原有字段并追加 `status`。
- 以 `(formula, reference_path)` 作为一个 reference structure 组；组内任一 Top-N 记录 `is_match=True` 时，整组写入 `success.csv`，否则写入 `fail.csv`。
- CLI 新增 `--success-output` 和 `--fail-output`，默认分别写入结果 CSV 所在目录的 `success.csv`、`fail.csv`。

### 影响与迁移

- StructureMatcher、候选能量排序、匹配参数和输入 CSV 格式均不变；旧的主结果 CSV 仍保留。
- 下游统计应按 `status` 或文件名读取分组结果；每个分组文件保留该组的全部 Top-N 候选记录，便于继续分析能量和位移指标。

### 验证

- 新增测试验证组内部分成功进入 `success.csv`、组内全部失败进入 `fail.csv`，并确认两个文件字段一致且包含 `status`。
- matching 和 matching CLI 测试共 `15 passed`。

## 2026-09-24：CryoXplorer 不兼容命名迁移

### 项目入口、Python 包、Slurm 模板和当前文档

- 项目发行名由 `airss-benchmark` 改为 `cryoxplorer`，Python 包由 `airss_benchmark` 改为 `cryoxplorer`。
- 公共 CLI 统一为 `cryox benchmark/generate/relax/select/match/slurm`，顶层分发器复用各模块现有 `main(argv)`。
- 新增 `python -m cryoxplorer` 入口；Slurm 脚本通过 `cryox slurm worker` 执行 array worker。
- Slurm job 名称、脚本日志前缀和 relaxation 线程前缀改用 `cryox`/`CryoXplorer`。

### 影响与迁移

- 本次为有意的不兼容迁移，不再注册 `bbm` 和 `airss-*` 命令，也不再提供 `airss_benchmark` 导入包。
- 数据目录、AIRSS 文件格式、计算参数、筛选算法和匹配逻辑不变。
- 调用方需要重新执行 `python -m pip install -e .`，并更新 CLI 命令与 Python import。

### 验证

- 顶层分发测试覆盖根帮助、无子命令帮助、参数转发和模块级帮助。
- 运行完整单元测试，并对 `cryox` 六个子命令和 `python -m cryoxplorer` 执行帮助冒烟测试。

## 记录新变更的模板

```markdown
## YYYY-MM-DD：<模块/主题>

### 变更
- <代码、接口、Schema、默认值或目录变化>

### 原因
- <问题、约束或设计目标>

### 影响与迁移
- <受影响的调用方、旧数据/计划是否兼容、如何迁移>

### 验证
- <测试、计划 ID、输出完整性或性能证据>
```
