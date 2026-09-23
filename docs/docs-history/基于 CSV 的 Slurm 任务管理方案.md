# 基于 CSV 的 Slurm 任务管理方案

## 1. 目标

在现有 `bbm`、`airss-generate` 和 `airss-relax` 之上增加一个轻量 Slurm 管理层，实现：

- 读取一个或多个 benchmark CSV，校验并按化学式去重；
- 生成可审计、可重现的任务计划；
- 使用 Slurm job array 提交候选生成和结构弛豫任务；
- 通过 `squeue` 和 `sacct` 近实时汇总状态；
- 跳过已完成任务，仅重提可恢复的失败项；
- 保留失败记录，不覆盖已冻结的候选结构。

首版优先级是简单、稳定和低维护成本，不实现数据库、常驻服务、Web 界面、通用 DAG 调度器或候选级动态分片。

## 2. 核心决策

### 2.1 使用一个 Python CLI，不引入新服务

新增命令 `airss-slurm`，以普通命令行程序完成计划、提交、查询和重试。运行信息保存为 JSON/TSV 文件，不依赖 SQLite、Redis 或调度守护进程。

### 2.2 首版以“化学式 × 阶段/后端”为任务粒度

- generation：每个唯一化学式是一个 array task；
- relaxation：每个“化学式 × 后端”是一个 array task；
- 同一化学式对应多个参考多晶型时，仍只生成一份候选库；
- 不在首版内对单个化学式的候选进一步分片。

该粒度可直接复用现有 CLI，且避免多个任务并发写入同一 `generation/` 目录。当单个化学式的候选量大到超过作业时限时，再将候选级分片作为后续扩展。

### 2.3 候选生成和弛豫分为两个阶段

```text
CSV -> plan -> generation array -> 完整性检查 -> relaxation array(s) -> 结果汇总
```

只有候选库完整的化学式才能进入 relaxation。不使用一个“任意 array task 失败就阻塞整个后续 array”的单一 `afterok` 依赖；管理器在阶段边界重新计算可执行项，仅提交 generation 成功的化学式。

### 2.4 状态以结果文件为准，Slurm 状态为运行证据

Slurm 的 `COMPLETED` 只说明 shell 返回码为 0，不足以证明科学输出完整。最终成功必须同时满足：

- generation：候选数达到计划值，文件可读，且没有正在写入的临时目录；
- relaxation：`summary.json.status == "COMPLETE"`，输出数等于输入数，并且所有预期 `.res` 存在。

## 3. CSV 输入契约

### 3.1 支持的 CSV

直接读取 `bbm` 产生的 `data/benchmark/<dataset>/csv/*.csv`。

必需列：

| 列 | 用途 |
|---|---|
| `formula` | 生成目录名和任务去重主键 |

可选列：

| 列 | 用途 |
|---|---|
| `system_id` | 保留参考结构身份 |
| `difficulty` | 状态汇总和后续统计 |
| `material_id` | 溯源 |
| `reference_cif` | 记录参考结构路径 |

### 3.2 解析规则

1. 使用 Pymatgen `Composition(...).reduced_formula` 得到规范化化学式；
2. 按规范化化学式去重，保留所有来源 CSV 行的 `system_id`；
3. 拒绝空值、无效化学式、不安全路径字符和同一 `system_id` 的冲突记录；
4. 计划生成后不再重读原 CSV，作业只读计划快照；
5. 保存原 CSV 绝对路径和 SHA-256，便于审计输入变化。

## 4. CLI 设计

```bash
# 1. 生成计划，不提交
airss-slurm plan \
  --csv data/benchmark/crystal_bench_v1/csv/L1.csv \
  --csv data/benchmark/crystal_bench_v1/csv/L3.csv \
  --candidate-count 1000 \
  --seed-cell ref_seed.cell \
  --backend torch_sim \
  --plan-root reports/slurm

# 2. 查看将要提交的任务
airss-slurm status reports/slurm/<plan_id>

# 3. 提交候选生成阶段
airss-slurm submit reports/slurm/<plan_id> --phase generation

# 4. 近实时监控，Ctrl-C 只退出监控，不取消作业
airss-slurm watch reports/slurm/<plan_id> --interval 10

# 5. 仅重提可恢复的失败项
airss-slurm retry reports/slurm/<plan_id> --phase generation

# 6. 仅为候选库完整的化学式提交弛豫
airss-slurm submit reports/slurm/<plan_id> --phase relaxation --backend torch_sim

# 可选的前台串行控制：提交、监控 generation，然后提交 relaxation
airss-slurm run reports/slurm/<plan_id> --interval 10
```

建议子命令：

| 命令 | 行为 |
|---|---|
| `plan` | 校验 CSV 和参数，写入不可变计划 |
| `submit` | 根据当前输出筛选待执行项，提交 array |
| `status` | 执行一次状态同步并打印汇总 |
| `watch` | 轮询 `squeue`/`sacct` 并刷新汇总 |
| `retry` | 只重提可恢复且未超过次数上限的项 |
| `run` | 可选便捷命令，在前台按阶段运行整个计划 |
| `worker` | 仅供 sbatch 脚本调用，执行一个 array index |

`run` 不是守护进程。如果登录会话不稳定，用户可在 `tmux`/`screen` 中运行，或分别执行 `submit` 和 `watch`；已提交的 Slurm 作业不依赖管理器持续存活。

## 5. 计划目录

```text
reports/slurm/<plan_id>/
├── plan.json
├── tasks.tsv
├── state.json
├── inputs/
│   └── <source-name>.csv
├── submissions/
│   └── <submission_id>.json
├── scripts/
│   ├── generation.sbatch
│   └── relaxation-<backend>.sbatch
└── logs/
    ├── generation-%A_%a.out
    └── relaxation-<backend>-%A_%a.out
```

### 5.1 `plan_id`

`plan_id` 由以下规范化内容的 SHA-256 前 16 位生成：

- CSV 内规范化并去重后的化学式及其来源记录；
- 候选数、seed cell 哈希和结构根目录；
- 后端及实际弛豫参数；
- 计划 Schema 版本。

Slurm 资源设置不改变科学身份，但要在每次 submission 快照中记录。已存在的同 `plan_id` 目录不默认覆盖。

### 5.2 `tasks.tsv`

一行对应一个规范化化学式，至少包含：

```text
task_index  task_id  formula  system_ids  difficulties
0           12ab...  Si       mp-149      L1
1           34cd...  TiO2     mp-2657,... L3,L5
```

`task_index` 从 0 开始，在计划生命周期内不变。不在 sbatch shell 中用 `eval` 解析 TSV；`worker` 通过 Python CSV 读取器按 `SLURM_ARRAY_TASK_ID` 取行并再次校验化学式。

### 5.3 `state.json`

`state.json` 是可重建的缓存，不是唯一真相源。其内容由以下三者合并得到：

1. `plan.json` 中的预期任务；
2. `squeue`/`sacct` 返回的调度状态；
3. generation 文件或 relaxation `summary.json` 的完整性检查。

所有 JSON 使用临时文件后原子替换，并包含 `schema_version` 和 `updated_at`。

## 6. Slurm 提交方式

### 6.1 Job array

每个阶段/后端一个或多个 job array：

```bash
sbatch --parsable --array=0-199%20 ... generation.sbatch
```

- `%20` 是用户配置的最大并发数；
- 重试时使用稀疏 array，例如 `--array=3,8,21%5`；
- 保存 `sbatch --parsable` 返回的 job ID；
- 脚本中使用 `set -euo pipefail`，打印 plan ID、task ID、formula、hostname 和开始/结束时间；
- shell 只负责环境激活和调用 `airss-slurm worker`，业务逻辑全部保留在 Python 中。

### 6.2 资源参数

`plan` 接受少量常用选项：

```text
--partition --account --qos --time --cpus-per-task --mem --gres --array-concurrency
```

generation 和每个 relaxation backend 可使用独立资源组。集群特有选项允许通过受校验的重复 `--sbatch-option key=value` 传入，内部使用参数列表调用 `sbatch`，不拼接 shell 命令字符串。

### 6.3 环境

计划必须显式记录环境激活脚本或 Python/AP 可执行路径。默认 sbatch 脚本可执行：

```bash
source /home/taokuijun/.Structure-search/bin/activate
```

并在 worker 开始时检查 `airss-generate`、`airss-relax`、`ap` 和所需模型。环境检查失败应立即退出，不进入自动重试循环。

## 7. 状态与监控

### 7.1 统一状态

| 状态 | 含义 |
|---|---|
| `PLANNED` | 计划中存在，尚未提交 |
| `PENDING` | Slurm 排队中 |
| `RUNNING` | Slurm 正在运行 |
| `SUCCEEDED` | 结果完整性检查通过 |
| `RETRYABLE` | 可安全使用相同科学参数重试 |
| `FAILED` | 程序或输出失败，需要查看日志 |
| `BLOCKED` | 前置阶段不完整或存在需人工审核的部分输出 |
| `CANCELLED` | 用户或管理员取消 |
| `UNKNOWN` | `sacct` 尚未可见或集群无法查询 |

状态优先级为：完整结果 > 活跃 Slurm 状态 > Slurm 终态 > 本地计划状态。`sacct` 存在短暂延迟时先标记 `UNKNOWN`，不立即判定失败。

### 7.2 近实时监控

`watch` 默认每 10 秒：

1. 用一次 `squeue --json` 或稳定的自定义格式查询所有活跃 job ID；
2. 对不再活跃的 job ID 用一次 `sacct --parsable2` 查询终态；
3. 检查对应输出文件；
4. 原子更新 `state.json`；
5. 打印按阶段/后端聚合的计数、失败任务及日志路径。

这是轮询式近实时监控，不对 Slurm 做高频请求。当所有已提交任务进入终态时自动退出。

## 8. 失败恢复与断点续算

### 8.1 通用规则

- 默认最多自动重试 2 次，避免永久失败无限占用队列；
- `PREEMPTED`、`NODE_FAIL`、`BOOT_FAIL` 和明确的短暂 I/O 错误可自动重试；
- `OUT_OF_MEMORY`、`TIMEOUT`、环境错误、参数错误和数值失败不盲目自动重试；
- 重试不改变候选数、随机参数、calculator 或弛豫阈值；
- 若需要改变科学参数，生成新 `plan_id`，不把它伪装成失败重试；
- 每次提交保存 `attempt`、job ID、array index、资源参数和时间戳。

### 8.2 generation 的原子发布

现有 `airss-generate` 会保护部分候选库，不会自动追加。Slurm worker 应进一步使用同一文件系统下的临时目录：

```text
data/airss_structures/.staging/<plan_id>/<formula>/
```

1. 在 staging 中调用 `airss-generate`；
2. 校验候选数和必需文件；
3. 目标 `<formula>/` 不存在时，使用同文件系统原子 rename 发布；
4. 目标已完整时视为成功跳过；
5. 目标已存在但不完整时标记 `BLOCKED`，不自动合并或删除。

未发布的 staging 目录保留供调试。重试时新建 attempt staging 目录，不把部分结构补入正式候选库。

### 8.3 relaxation 的恢复

首版实现化学式级断点：

- 完整 `run_id` 由现有 `airss-relax` 自动跳过；
- 不完整的 `run_id` 目录必须先保留为带 attempt 和时间戳的失败记录，再用原参数重跑整个化学式；
- 归档和重试必须由一个明确的 `--retry-incomplete` 路径实现，默认 `airss-relax` 仍保持“看到不完整目录就停止”的保护行为；
- 同一任务通过排他锁避免并发重试。

为避免管理脚本擅自操作科学结果，建议将“归档不完整 run 并重跑”实现在 relaxation 模块内，Slurm 管理器只调用该公开选项。

### 8.4 重连与断点续算

CLI 进程退出后，再次执行 `status` 或 `watch` 即可根据 submission 记录、Slurm 和输出文件重建状态。再次执行 `submit` 时：

1. `SUCCEEDED`、`PENDING` 和 `RUNNING` 项不重复提交；
2. 前置未完成项标记 `BLOCKED`；
3. 只将 `PLANNED` 项和用户明确选中的 `RETRYABLE` 项写入新 array；
4. 任务计划、旧 submission 和旧日志不被覆盖。

## 9. 并发与一致性保护

- 每个计划的 `submit`、`retry` 和状态写入使用 `fcntl.flock`；
- worker 对“化学式 × 阶段/后端”获取独立锁；
- 锁文件只用于互斥，不将其存在视为任务正在运行；
- worker 启动时仍要检查 Slurm 身份和最终产物；
- 不提供默认自动删除、覆盖或取消功能；
- 首版不实现自动 `scancel`，如后续增加，必须要求显式 job ID 和二次确认。

## 10. 建议代码结构

```text
src/airss_benchmark/slurm/
├── __init__.py
├── cli.py          # argparse 子命令
├── plan.py         # CSV 解析、去重、plan_id 和快照
├── scheduler.py    # sbatch/squeue/sacct 参数列表封装
├── status.py       # 输出完整性检查和状态合并
├── worker.py       # 执行单个 array task
└── templates.py    # 仅两个小型 sbatch 模板

tests/unit/
├── test_slurm_plan.py
├── test_slurm_scheduler.py
├── test_slurm_status.py
└── test_slurm_worker.py
```

`pyproject.toml` 增加：

```toml
[project.scripts]
airss-slurm = "airss_benchmark.slurm.cli:main"
```

不引入新的第三方调度依赖；继续使用标准库 `csv`、`json`、`hashlib`、`subprocess` 和 `fcntl`。Pymatgen 已是项目依赖，可用于化学式规范化。

## 11. 实施顺序

### 里程碑 1：计划与干运行

- 实现 CSV 校验、化学式去重、`plan_id`、`plan.json` 和 `tasks.tsv`；
- 实现 `status`，只基于本地输出判断 `PLANNED/SUCCEEDED/BLOCKED`；
- 提供 `submit --dry-run`，打印完整 `sbatch` 参数列表但不提交。

### 里程碑 2：Slurm 提交与监控

- 实现 generation/relaxation array 脚本和 `worker`；
- 实现 `sbatch --parsable`、`squeue` 和 `sacct` 封装；
- 实现 `submit`、`status`、`watch` 及 submission 快照；
- 用伪造 Slurm 命令输出完成单元测试。

### 里程碑 3：安全重试

- generation 增加 staging 和原子发布；
- relaxation 增加显式的不完整 run 归档/重试接口；
- 实现失败分类、最大重试次数、稀疏 array 重提和互斥锁；
- 测试断线重连、重复提交、部分输出和 Slurm 查询延迟。

### 里程碑 4：小规模集群验证

- 先使用 2–3 个小体系和少量候选验证 generation；
- 使用 CPU torch-sim 验证完整两阶段流程；
- 人工制造一次失败和一次中断，验证重试只覆盖目标 array index；
- 确认完成项不会重算，失败日志不会被覆盖。

## 12. 验收标准

1. 多个 CSV 中的重复化学式只产生一个 generation 任务；
2. `plan` 重复执行得到相同 `plan_id` 和任务顺序；
3. `submit` 不会重复提交正在运行或已完成的任务；
4. 退出并重新启动管理器后，状态能从 Slurm 和文件系统恢复；
5. array 中单个任务失败不影响其他化学式，`retry` 只重提对应 index；
6. 部分 generation 不会被并入正式候选库；
7. 不完整 relaxation 不会被误判为成功，重试前会保留原记录；
8. Ctrl-C 退出 `watch` 不会取消 Slurm 作业；
9. Slurm 不可用时，`plan`、本地完整性检查和 `submit --dry-run` 仍可测试；
10. 所有科学参数、资源参数、job ID、array index、日志和尝试次数都可追溯。

## 13. 首版明确不做的事

- 不做自动资源估算和动态扩缩容；
- 不做任意 DAG 或多级 pipeline 描述语言；
- 不做单个化学式内的候选分片和动态负载均衡；
- 不做自动修改弛豫参数或科学配置的“智能重试”；
- 不做自动删除、覆盖结果或取消作业；
- 不做另一套后端适配层，仍由 AP 负责实际计算。

这些边界可以防止首版演变成一个难以测试和维护的通用工作流系统。
