# Architecture Evolution（项目架构演化）

## 2026-11-19: P4-C2/C3 external model Generators after real GPU verification

MatterGen and CrystalFlow register finite external Candidates; no Workflow/AP/Records/Frozen loop changes.
Core modules normalize model-specific conditions and declare local assets. A small independent package calls pinned
upstream APIs and writes offline CELL files; one shared writer avoids duplication between incompatible environments.
Source and environment inventories are ordinary resources, not a second environment manager or checkpoint format.
Two failing tests demonstrated that missing external Python and unsupported formula input were previously accepted
by preflight. Registry's default-False `requires_external_python` and existing modes now enforce these requirements
after the replay short-circuit. Existing descriptors and saved schemas are unchanged.
Native and CLI GPU evidence, remaining limitations and file deltas: [report](../implementation/p4-deep-generators-20261119/report.md).

## 2026-11-19: P4-C1 PyXtal through the existing Candidates path

PyXtal adds a lazy CPU/formula Adapter and an optional dependency extra. Algorithm-specific configuration, bounded
sampling, full cell counts and strict space-group verification live in that Adapter. Existing CELL export, supervised
preparation, prepared.json, freezing, Workflow, AP and Records remain unchanged. No new execution/control layer or
schema was introduced. MatterGen/CrystalFlow native GPU verification remains a prerequisite to their integration;
prepared environments and CPU checkpoint loading do not satisfy it. Evidence and per-file changes are in the
[P4 report](../implementation/p4-20261119/report.md).

## 2026-11-17: P3 optional Generator runtime, unchanged execution kernel

One optional runtime block is extracted by the existing Generator config loader. Default generation stays in Core
Python with its legacy thread settings; device defaults to CPU independently of relaxation. Local/Slurm validate
the maximum sequential-stage CPU budget and CUDA request; no new executor or GPU allocator is added.

For explicitly declared external finite Adapters, the same AP supervisor runs a stdlib-only bridge with the selected
Python, then a bounded Core generation worker finalizer. This keeps actual structure validation cancellable without
installing Core in the external environment. Both paths write the same prepared.json and use existing freeze,
Records and resume. The temporary bridge request/response is IPC, not another checkpoint/state machine.
AP additionally reaps owned external descendants after cancellation or leader exit. The outer first-cancel 15s
rule is unchanged. AIRSS combined seed/search retains its original coupled relaxation resources.

Contract and limits: [Generator runtime](generator-runtime.md). Research decisions, file/line deltas and test evidence:
[P3 report](../design/generator-runtime-p3-20261117/report.md). No new dependency, scientific algorithm,
Task/Records schema, model download or automatic environment management is introduced.

## 2026-11-17: P2 explicit task identity and actual candidate composition

The formula/CSV entry retains schema-3 manifests and public formula directories. `run --task-config` adds
schema-4 `generation-tasks` with independent task IDs, Adapter-declared modes and normalized conditions.
One Generator/resource configuration serves the tasks in a run. Identity helpers route both schemas through
the same local/Slurm worker, locked Workflow loop, AP, frozen candidate store and Records transaction.
New public paths are `OUTPUT/tasks/TASK_ID`; no placeholder formula is used for chemistry constraints.

A shared candidate inspector reads actual CELL composition and geometry. Finite inputs are checked before
AP; both generate/search result ingestion reject invalid or wrong-composition inputs. This intentionally
closes the former generation-only composition gap. Schema-3 valid record shapes remain unchanged; schema-4
records retain actual composition and enforce endpoint atom-count preservation. Task intents bind run/task/config.
The P0 cancellation deadline, optimizers, AP commands and scientific AIRSS/TCSP code remain unchanged.

```mermaid
flowchart TD
    CLI[Formula / CSV or explicit task YAML] --> PREP[Shared prepare_run: immutable schema 3 or 4]
    PREP --> EX[Existing local or Slurm executor and worker]
    EX --> LOOP[run_formula or run_task: same locked loop]
    LOOP --> REG[One lazy Generator registry]
    REG --> SEED[Existing AIRSS seed / AP Search]
    REG --> POOL[Finite candidates / existing prepare and freeze]
    POOL --> CHECK[Actual structure and Adapter condition checks]
    CHECK --> AP[Existing AP Relax or generation commit]
    SEED --> INGEST[Shared ingestion validation]
    AP --> INGEST
    INGEST --> REC[One Records transaction / schema-specific identity and paths]
    REC --> EVAL[Composition-scoped matching and selection]
```

Full contracts, count semantics and limits: [Task contract](task-contract.md).
Implementation and test evidence: [P2 report](../design/task-candidate-p2-20261117/report.md).
There is no production unconditional/property model, cross-composition energy ranking, new scheduler or data migration.

## 2026-11-17: P1 Generator Adapter boundaries

The static registry now owns protocol lookup and lazy Adapter routing. The common YAML loader delegates
algorithm fields, defaults and resource declarations to AIRSS/TCSP Adapters. TCSP alone assigns and validates
`topn`; Workflow retains the public forwarding argument without assuming candidates imply TCSP.
`generation/export.py` owns the unchanged Structure-to-CELL implementation; the TCSP import remains an alias.
Finite candidates continue through the same bounded preparation child, frozen checkpoint and formula loop.
AP, Records, execution, cancellation, Slurm and schema are unchanged. A test-only Adapter exercises this path
without TCSP options or modifications to the loop. Only the progress prefix reads the selected generator name;
existing AIRSS/TCSP wording remains unchanged.

```mermaid
flowchart TD
    CLI[CLI / local or Slurm / formula worker] --> W[Workflow: fixed formula, budgets, recovery]
    W --> R[Static registry: seed or candidates]
    YAML[Common YAML loader] --> R
    R --> A[AIRSS Adapter: seed configuration and preparation]
    R --> T[TCSP Adapter: topn, resources, finite preparation]
    T --> X[Shared Structure to CELL]
    A --> S[Existing AP Search / build-only]
    T --> F[Existing preparation worker and frozen library]
    F --> B[Existing batch loop: commit generation or AP Relax]
    S --> REC[Existing Records: intent, hashes, terminal commit]
    B --> REC
```

See [Generator contract](generator-contract.md) for signatures, resource identity, error/recovery rules and
fixed-formula limits; the [P1 report](../design/generator-decoupling-p1-20261117/report.md) records
before/after dependencies and verification evidence.

## 2026-11-11: New-run CLI defaults and directory ownership

The CLI selects generation unless a backend is explicit. It preflights all CSV inputs and target paths, then
prepares one immutable run per CSV using the existing worker/executor chain. Local runs execute sequentially;
Slurm arrays remain independent, with additive concurrency. There is no cross-run scheduler or rollback.
New default directories share the manifest ID: `ROOT/outputs/ID` and `ROOT/runs/ID`; explicit single-run paths
stay exact, while multi-CSV explicit paths are containers. The CLI determines roots from CSV parent, explicit
AIRSS seed parent without CSV/replay, or launch cwd. Preparation freezes final absolute paths; resume and
compute-node workers read them without root inference. Locks, input hashes, publication intents and result
commit semantics are unchanged. Historical files are not migrated or rewritten.

## 当前基线：0.2 统一 Workflow（2026-10-30）

2026-11-02 本地四等级数据整理：L1/L3/L5/L8 的结构根目录统一为 `data/csp_csv/L*_1000`，
显式控制目录统一为 `data/imported_runs/L*_1000`，L5/L8 的生成控制记录位于 `generation-run/`。
通过离线移动与更新 manifest 的路径、配置哈希和公开 run 元数据完成，不新增主流程兼容分派。
旧配置快照和移动日志保存在 `reports/layout/20261102-unify`；所有重复结构树保留于隐藏备份目录，
结果 JSON、结构字节、候选 ID 与科学参数不变。此为已完成数据和本地脚本的路径约定，不改变 CLI 默认值。

主任务是一个 formula 的目标循环：生成后立即弛豫，或重放冻结输入；校验后提交候选记录，再检查停止条件。
本地与 Slurm 运行同一个 `cryoxplorer.worker`。不再保留 generation/relaxation 专用计划、旧 Slurm plan Schema 2/3/4 分派、
隐式 legacy CLI 分支或 shard/chunk 多级发布。用户已确认本轮不新增 DFT、训练和迭代生成接口。

```text
CLI run / resume
  -> 一份 run.json 与输入快照
  -> local execution / Slurm execution
  -> 同一个 formula worker
  -> workflow：恢复、停止条件、下一个有界批次
  -> AP：search（生成后弛豫 / build-only）或 relax（冻结输入重放）
  -> records：候选校验与原子提交
  -> 已有 selection / matching：只读显式 run
```

### 模块边界

| 模块 | 负责 |
| --- | --- |
| `workflow.py` | RunOptions、一次预检、不可变运行描述、formula 循环、预算与恢复 |
| `worker.py` | 统一进程入口、SIGTERM/SIGINT 与退出码 |
| `ap.py` | 公共 AP 命令、实时日志、有界进程、超时/发散/环境失败、批次观测 |
| `records.py` | 输入/输出哈希、严格 RES 校验、一次提交、进度重建与缓存 |
| `execution.py` | 本地 formula 进程池、不重叠逻辑 CPU 槽位、取消与清理 |
| `progress.py` | 本地执行与只读 status --watch 共用的进度条、活动 Spinner、轮播与限频摘要 |
| `generation/registry.py`、`airss.py`、`tcsp/preparation.py` | 延迟选择 seed / candidates 准备；不包含调度 |
| `config/generators.py`、`config/*.yaml` | Generator 专属 YAML 默认值、解析和校验；拒绝公共参数 |
| `generation/worker.py`、`frozen.py` | 有界准备子进程及一次原子 CELL 快照；复用原 formula 循环 |
| `relaxation/config.py` | Symmetrix/ASE/torch-sim 配置、能力参数和线程环境 |
| `slurm/{scheduler,execution,status}.py` | array 提交、调度查询与观测；不判断候选是否收敛 |
| `inputs.py`、`datasets/*` | 输入去重、来源快照；共享 schema 中唯一的 formula 规范化规则 |
| `evaluation/*` | 既有排序/匹配算法，读取明确 run 的已提交结果 |
| `locking.py` | 本地/Slurm 共用单写入者锁 |

没有通用 DAG、消息队列、插件管理框架或新的空占位包。新增算法只能提供实际需要的 generator 实现；
不能为了兼容旧调用重新引入 backend adapter、阶段 worker 和第二套执行路径。

### 按实际执行机制展示进度（2026-11-08）

复用 `progress.py` 的 Rich Live/Progress，AIRSS 显示已知尝试预算和独立生成/收敛结果；
TCSP 未冻结前只显示准备 Spinner、formula、topn、阶段用时，冻结后按实际保留数量显示提交/弛豫处理。
Replay 使用已知冻结库大小；并行公式尚有未知总数时隐藏累计结构百分比。首批新结果前不显示零速度。

Workflow 在准备、校验冻结候选、提交和 AP 批次开始时，将可选 `activity`（name、started_at、batch_size）
写入 progress.json。新增活动快照只更新缓存，不发布 summary，不进入候选记录、配置哈希或停止/恢复判断；
终态清除活动。旧 worker 未上报活动时显示“阶段信息未上报”，不猜测内部进度。
本地观察保留 worker 已报告的 STOPPED；Slurm 的可选 display_status 只用于渲染，原 status 仍保护重复提交。
无心跳线程、新状态机或新的生成/弛豫调用；权威候选记录、调度逻辑和执行机制保持不变。

### TCSP 独立核心提取（2026-11-05，3.2）

2026-11-08 的局部修复：元素映射改为在已解析 Structure 副本上同时替换物种，不再顺序替换 CIF 文本。
模板级/映射级失败通过 `candidate_errors` 和日志显式记录；部分成功的错误清单随已有 prepared.json 原子冻结并
参与准备哈希，全部无有效候选则准备失败。未增加执行路径或状态机，不改变检索、BERTOS、映射排序及评分。

`generation/tcsp` 提供只读外部资源配置和 `TCSPGenerator.generate`，返回未弛豫 Structure、来源元数据及检索/氧化态序列。
保留 TCSP 正常价态路径与已知首行跳过；错误回退、错误组成和无效结构明确拒绝。模型按对象延迟加载并复用；
不包含 CHGNet、子进程、临时 CSV、发布或调度，不注册到 registry，不改变 AIRSS/Workflow/CLI/AP。
TCSP MIT 改编保留声明；推理通过官方 Transformers API 新实现，不导入/复制 GPLv3 BERTOS 脚本，资源不随包分发。
初次 3.2 先复用 `.TCSP` 环境验证；随后在 `.Structure-search` 建立 4.57.6 兼容基并升级至 5.22.1，
两版真实 8 候选、完整 1,400 次编码/预测均与原版一致。新推理用显式 vocab 字典保留原词表空格和 token ID，
避免新版文件解析归一化改变模型输入；所有科学计算库保持原版本。本阶段不是 CELL/replay 集成，详见 `reports/modulu_spilit/tcsp-integration-analysis.md`。

### TCSP CELL 导出与 replay（2026-11-05，3.3）

`tcsp.export_candidates` 将现有生成结果写为普通 formula/generation/candidate_0001.cell 等，
默认只导出 CELL；可选 JSON 不改变 CELL，不被 Workflow 读取。离线 ASE IO 写后验证几何，输出目录独占创建。
直接复用 input_candidates、原批次/停止/恢复/AP relax/records 提交，无 library.json、metadata 冻结或新状态管理。
此前强制来源清单设计已撤回；生成算法、BERTOS、依赖、registry、Workflow、AP、CLI、AIRSS 均不变。
真实 8 候选完成 Mock replay，ASE/MACE 的一次两步真实调用产出 NONCONVERGED RES；Symmetrix 超时仍待独立定位。
本节记录 3.3 当时的边界；后续阶段 4 已实施，见下节及总报告第 15 节。

### TCSP 候选命名（2026-11-08）

TCSP 新导出使用 `<规范化化学式>-<YYMMDD-HHMMSS>-<导出序号>-<uuid6>.cell`，例如
`DyCu-261108-103015-0001-a1b2c3.cell`。化学式复用 datasets 的规范化规则，时间戳与 UUID 格式参考 AIRSS；
仅使用标准库，不增加 AIRSSpy Python 依赖。一次导出共用时间戳，序号宽度至少四位、按整批数量扩展，
使同一 formula 的文件字典序保持 TCSP 原始候选顺序。该序号不是 Workflow attempt。

名字只在 `tcsp/export.py` 生成一次，CELL 与可选 sidecar 的 `cell_file` 共用；结构序列化保持原样。
准备清单冻结路径、顺序和哈希后，现有 replay/AP/records/评估继续原样传递 stem，不再重命名。
旧 `candidate_0001.cell` 清单和已提交记录仍按原名读取、恢复；不批量重命名、不重写历史哈希，
也不在已有生产候选目录追加新命名文件。冻结前未完成的准备仍按既有规则重试；完成冻结后恢复不重新命名。
目录独占创建、文件排他写入、发布意图和拒绝覆盖机制保持原样，未新增命名开关或记录 schema。

### 公共执行接口与算法数量语义（2026-11-07，当前）

新 run.spec 仅保存 num_structures、chunk_size、candidate_timeout、max_running_time 等实际执行参数，
不再写入 max_attempts、target_successes、time_budget_seconds。AIRSS 的缺省数量在预检中解析为 1；
TCSP/replay 缺省无额外上限。显式 TCSP 数量在原生算法返回后、导出前截取前 N 项，
prepared.json 冻结的 CELL、消费顺序、进度 candidate_count 和结果记录保持一致。
CLI --topn 默认 10，仅适用于直接 TCSP，冻结在有效 generator_config 中，不从 YAML 读取。

资源配置：AIRSS seed_cell 进入 YAML，可被 --seed-cell 覆盖；TCSP 五类资源路径相对 resource_root 解析，
集中在 config.generators.tcsp_resource_paths 校验。原核心、BERTOS、替换、CELL IO 和 records 提交算法不改。
TCSP 纯生成不需要 AP，AP launcher/hash 可为空；所有纯生成均不检查弛豫模型、不准备 Symmetrix 缓存。
CPU 线程与原 local/Slurm worker/进程组清理保持不变。时间参数仅改名 --max_running_time，预算语义不变。

候选准备完成即将实际 candidate_count 写入可重建进度缓存，进度条从未知/上限更新为实际有限数量。
Slurm 跳过完成任务前校验真实提交记录和冻结输入数量，不信任可选 metadata 或缓存宣称的完成数。
历史 schema-2 spec 的数量/时间字段及显式成功目标仅在恢复时读取，继续使用原配置和未截断的历史冻结库；
不改写旧 run.json、不重新调用生成算法，没有另建执行框架或旧 API 分派。
后续各小节中先前的默认数量与 CLI 记录为历史演化背景，以本节及集成报告第 16 节为准。

### 新运行统一固定数量（2026-11-07）

公共 CLI 删除 --target-successes、--max-attempts，只使用 --num-structures，默认每个 formula 处理 1 个。
RunOptions 缺省同步为 target_successes=None、max_attempts=1；chunk-size 不变。
内部字段和已有成功目标判断保留用于历史冻结运行及显式 Python 调用，旧运行 resume 不重解释或改写参数。
新任务完成次数预算即 DONE，不会为追求收敛数量补算；converged 计数仍独立记录。
TCSP 核心仍准备其完整有限候选集，默认只消费一个，不改变模板选择或生成算法。

### CLI 数量选项更名（2026-11-07）

固定数量入口从 --stop-after-attempts 更名为 --num-structures，chunk-size 不变。
仅改变 CLI 名称：仍映射到既有 RunOptions.max_attempts，并关闭隐式成功目标。
不改变生成/批次/停止/失败计数、有限候选耗尽和结果提交规则；run.json 内部字段不迁移，resume 不受影响。

### 统一 Generator 准备（2026-11-06，阶段 4）

CLI 默认仍为 AIRSS；按 --generator 自动读取包内 src/cryoxplorer/config/同名.yaml，--generator-config 可换路径。
公共运行/弛豫参数不进 YAML。使用 PyYAML safe_load 读取包内默认配置或自定义 YAML；
有效配置仍冻结在 run.json，resume 不读取可变外部配置。YAML 随包分发；运行和结果 JSON 格式不变。
registry 返回简单字典 kind=seed / candidates：AIRSS 仍准备 seed，由 AP search/buildcell 真正生成；
TCSP 只调用原核心与 export_candidates，冻结全部 CELL，再复用原 replay 批次和 AP relax。
保存用户原始 formula 用于 TCSP 检索；标准化 formula 仅作为任务键，冲突的不同原式明确拒绝合并。

有界准备 child 由同一 formula worker 调用 ap.execute 的已有进程监控；使用公共 candidate_timeout 和总时间预算，
沿用进程组终止、SIGTERM、CPU 分配及日志。没有第二套调度器或阶段执行循环。
控制目录 FORMULA/.preparing 写完 prepared.json 后原子改名 .prepared；成功快照恢复时不重生成，
未提交的中断准备可重试。该文件是 CELL 顺序/内容哈希、资源哈希及运行归属的内部检查点，
不要求外部 library.json，也不读取可选模板/评分 JSON。已有提交与快照不符或快照丢失时拒绝重生成。

原 replay 原样消费外部 CELL。有限 generate-only 直接用原 GENERATED 提交，不运行 AP；
普通模式以原批次提交 RES。有限库耗尽时有成功目标则 STOPPED，无目标则 DONE/inputs_exhausted；
不循环候选，也不把 topn 当作尝试预算。公开目录仍按原 records 的 intent/终态提交规则发布。
可选 sidecar 留在 .prepared/candidates，不进入 records；records 只附加 preparation_hash 关联必要科学输入快照。
不更改 TCSP 核心、BERTOS、CELL 转换、依赖或 AIRSS 科学生成行为。完整实测见总报告第 15 节。

### 离线匹配的阶段选择（2026-11-03）

`evaluation.matching` 从显式 run 的已提交记录读取 generation 输入和/或 CONVERGED 的 relax 终态；
阶段选择不改变 workflow、AP 或候选提交。共用一个匹配器配置与 CELL/RES/CIF 读取入口，CELL 用 ASE 离线解析。
生成候选不作能量排序；匹配默认全量，数值 Top-N 仅用于单独 relax，底层 selection 的既有 Top-N API 保留。
读取批次复用经 `read_run` 验证的 manifest，逐记录仍校验路径、哈希和 RES，不为全量匹配重复解析同一 manifest。

结果按 formula/reference/stage 连续分组；`is_match=None` 表示异常或无法评价，与真实 False 区分。
formula 阶段组有任一命中即成功，无命中且存在异常/无候选则 unknown，只有完整负评价才 fail。
success/fail CSV 不混合两阶段，unknown 留在主表和 formula_summary；命中副本按 stage/formula 保存。
不新增阶段状态机、收敛状态筛选参数或隐式目录扫描；不自动计算 generation 的能量，也不纳入未收敛终态。

### 终端观测（2026-10-30）

本地主进程管理 futures 并每秒读取 formula 进度快照，统一渲染 Rich；worker 不打印终端进度、无新增通信或状态文件。
status --watch 复用同一展示，只读 status/缓存，独立 Ctrl-C 不取消计算。完成公式数只统计 DONE，
生成/固定尝试按 attempted，成功目标按 converged；重放总量受冻结输入大小限制。
只显示两个进度条与一个轮播详情；速率从本次观察的增量估算。非 TTY 每 30 秒摘要，--no-progress 可关闭。
Slurm 状态查询缓存最多 10 秒，每秒仍读取新快照/锁；普通 status 默认不使用缓存。
状态观察使用共享锁探测独占 worker，兼容当前 NFS4 的只读文件句柄。

### 候选与状态

每个 formula 一个写入者。候选 ID 保留 AIRSS/重放输入原名，attempt 是独立内部计数；身份为 run_id/formula/candidate_id。
结构发布前写持久化 intent，原始 `.cell` 和可验证输出先原子发布，终态 JSON 最后提交。
同一输出公式的发布锁保护跨运行冲突检查；只有相同 intent 的恢复或同一冻结重放库可复用已存在文件。
隐藏的 .owners/formula.json 绑定搜索与控制运行，防止两个提前创建的运行向同一生成库追加；重放不改所有权。没有提交 JSON 的孤立输出不会增加计数。
progress 是缓存，worker 从已验证候选重建；正常运行时增量维护计数，status 只读快照，不反复哈希全库。

候选终态：CONVERGED、NONCONVERGED、INVALID、GENERATION_FAILED、GENERATED。
运行状态：PENDING（未开始）、RUNNING、DONE（当前策略满足）、STOPPED（未达成功目标/中断/预算）、FAILED。
Slurm UNKNOWN 只是外部作业观测，不作为科学结果。调度器 COMPLETED、AP 返回 0 或存在 RES，都不能单独证明成功。
搜索模式要求明确收敛且数值/组成/结构格式通过检查；生成模式按尝试预算停止；重放输入可按固定尝试或输入耗尽停止。

### 有界执行与恢复

默认每 AP 进程一个候选，同一个 formula 保持 CPU 槽位，退出后再启动下一批。
AIRSS 复用原生 `ap run search --nmax B --code ml`；nmax 是尝试数，成功数由 records 判定。
较大批次受剩余成功目标和尝试预算限制，避免超额成功。torch-sim 重放支持进程内 batch 上限；CUDA 设备需显式分配。

`.work/batch.json` 记录保留的 attempt 和实际 native 文件映射；`process.json` 防止旧 AP 尚存活时重复启动；
`exit.json` 记录批次结果。SIGTERM 保存已完成候选，恢复时对已有原始候选补做 relax，尚未生成的尾部不伪造失败。
普通不收敛/优化失败不计成功；环境错误停止任务。模型变化会使未提交输出失效，不能恢复旧模型后静默接收可疑输出。

模型和 seed 固定为内容哈希；CSV 保存字节快照与解析行。AP 路径、launcher 哈希和软件版本进入运行留档。
当前 AIRSS 不提供受管固定随机流，原始候选用于审计和重放，不承诺以同配置重新生成同一序列。
模型内容或计算配置改变应新建 run；formula 数与调度并发不应被误认为候选成功数。

### 文件与资源

```text
<output>/<formula>/{<formula>.cell,generation/<native>.cell}
<output>/<formula>/relax/<backend>/<run_id>/{<native>.res,fail/,ap.log,run.json,summary.json,packed.res}
<control>/{run.json,inputs/,<formula>/{records/a<attempt>.json,progress.json,worker.log,.work/}}
```

2026-10-30 按用户要求恢复 L3_1000 的公开目录与 AIRSS 文件名；控制目录默认位于 output/.workflow/ID。
`--output-dir` 是结构根目录，`--run-dir` 是控制目录；两者同时支持本地和 Slurm，记录固定输出位置与 run_id。
只生成时没有 relax 目录。成功输出平铺于所选 backend/run_id，非收敛/无效结果及输入进入 fail；
summary 的 goal_reached 不把预算耗尽当成目标达成。packed.res 在停止/完成时从已提交成功记录重建，非每候选重写。
新任务只在 generation 保存唯一初始输入；extxyz/轨迹显式开启。不恢复阶段 worker、plan 或 shard/chunk 发布。
控制/候选 schema 升至 2；旧 schema-1 由显式离线脚本复制为只读副本，主循环不增加旧格式分派。
迁移恢复 native_id、RES TITL 和路径/哈希，不重新计算；生产 L3_1000 不变。
Symmetrix 模型转换缓存默认位于 run/.cache/models；2026-10-31 修正 NFS 回归后，JIT 缓存默认位于
节点本地 /tmp/cryoxplorer-<uid>/symmetrix-jit（用户私有 0700），依赖 Symmetrix 内容键与原子发布处理并发。
启动前探测 RENAME_NOREPLACE，拒绝不支持的显式缓存目录；日志记录线程预算、CPU 槽位和有效缓存路径。
缓存跨 AP 进程复用且不依赖可写 HOME。模型转换 JSON 仍按模型/物种键区分；科学输入与结果继续放共享文件系统。
显式环境缓存路径仍可覆盖，环境限制导致无法创建缓存时停止，不把它误判为候选不收敛。

CPU 和 AP 耗时按 formula worker 的直接子进程收集；批内成本均摊到候选，批级实际值保存在日志。
RSS 为轮询采样值，不能当作精确峰值；中断前尚未提交候选的成本应从批次日志/Slurm 审计，不能只累计成功结果。

### 迁移与范围

旧源码接口和阶段 CLI 明确退役，发行版本升为 0.2。旧实验数据不删除、不覆盖。
`scripts/import_legacy_run.py` 导入旧阶段目录；`scripts/restore_workflow_layout.py` 复制 schema-1 统一运行。
二者均为显式离线工具，调用方选择源数据与新位置，运行时没有旧格式分派。
2026-11-02 importer 增加显式 formula→run ID 映射的等级导入，每等级一个只读统一运行；
复用 records 校验/提交，保留原文件与旧 provenance，发布前要求逐公式计数一致。
现有 matching/selection 直接消费导入运行，无新增旧格式读取分支。
导入状态/收敛不明时只保留原始候选，不推断成功；模型来源不明则保持 unknown。导入运行只读，重算创建新的 replay run。
现有 datasets/reference 及筛选匹配算法保留；选择必须显式 run，已有提交结果无需等待所有公式结束即可读取。
旧阶段专用测试退役，由统一契约、真实子进程、恢复、数据完整性和 Slurm fake 测试覆盖；原 datasets/评价算法测试保留。

## 历史演化记录（以下不代表当前 CLI/模块布局）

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
| 匹配结构归档 | `cryox match` 在生成匹配 CSV 后按 formula 复制命中候选，并写入 `saved_candidate_path` | 归档分析工件而不改写原始弛豫结果；仅指定 `--structures-output-dir DIR` 时复制 |
| 匹配结果分组 | `cryox match` 按 `(formula, reference_path)` 聚合 Top-N 结果，写入 `success.csv` 或 `fail.csv` | 保留候选级原始报告，同时提供 reference structure 级成功率统计；分组文件增加 `status` |
| Input Data Layer 第一阶段 | `datasets` 新增标准 schema、reference 管理、dataset builder 和 `cryox dataset build`/`cryox getref` | 将 formula/本地 CIF/MP 补全统一为可验证的 `dataset.csv + references/`；matching 继续离线读取 `formula/reference_cif`，旧 benchmark 和脚本入口保持兼容 |
| benchmark 元数据输入 | `cryox benchmark --source csv` 按 material ID/formula 查询 MP，并输出统一字段与 `ref_<formula>.cif`；另一入口 `--source mp` 直接遍历 MP；进入分析前按 formula 选最低 hull 候选 | CSPbenchmark 元数据文件可直接进入结构分析；benchmark 仅保留 MP 全量和 MP 补全 formula 两种入口，且每个 formula 只保留一个参考结构 |
| datasets 内部收敛 | 新增 `datasets/mp.py`，将 MP 默认配置、共享定向查询和文档归一化从 benchmark/reference 中抽离；结构转换和安全命名归入 schema | 消除 schema 对 benchmark 的反向依赖和两套定向 MP 查询代码；公共 API、CLI、计算和输出保持不变 |
| datasets 发布硬化 | `getref` 以输入 CSV 父目录为唯一 reference 路径基准；标准 builder 先检查输出冲突，再发布规范化 CIF | 保证 CSV 内相对路径可解析、重复构建幂等，并避免未授权覆盖时预先写入 reference 副作用 |
| datasets 低风险去重 | benchmark、reference 和旧下载脚本共享 MP 索引/选择与 schema 基础能力；移除三个一次性 helper 和失败路径的空目录创建 | 保持八文件职责边界及全部外部入口，减少三套选择规则和重复 CSV/formula 处理，不引入新抽象层 |
| generation 边界收敛 | 以 `GenerationBackend` Protocol 定义最小接口，AIRSS 实现移入独立 `airss.py`，入口统一经 backend factory 选择，CLI、Slurm 和 relaxation 共享候选扫描 | 保留原 API/CLI/目录布局，消除四套扫描规则和 Slurm 对 generation CLI 的业务依赖；未引入可变 registry/service |
| generation 外围解耦 | `cryox generate` 只向所选 backend 传递专属参数；Slurm plan 固化 `generation_config`，worker 从 plan 经统一 factory 构造 backend | AIRSS 默认值和旧 plan 保持兼容；新增 backend 不再需要修改 worker，提交时也不能切换 plan 已冻结的生成方法 |
| CryoXplorer 命名迁移 | 发行名和 Python 包名统一为 `cryoxplorer`，公共 CLI 收敛为 `cryox` 子命令 | 旧包名与六个旧 CLI 不再注册；业务模块和数据布局保持不变 |

### 2026-11-09：新任务单份初始结构（schema 3）

统一提交层只发布 generation/<native>.cell，记录 input_path/input_sha256；取消公开 original 字段和双副本校验。
AIRSS 内部 *-orig.cell 发现、TCSP 冻结准备、发布锁/intent/原子提交和新任务中断恢复保持不变。
run/candidate 共用 SCHEMA=3，主执行和分析入口拒绝旧版本；上述 schema-2 导入说明仅为历史设计记录。
不提供兼容分派或历史迁移，不修改历史结构、记录和报告。新任务使用新控制目录及输出根；
新任务间显式冻结重放仍可按原有哈希规则复用输入。独立分析校验器和未来报告模板同步新合同。

### 2026-11-09：Symmetrix执行后端固定为配置要求的CPU

设备选择由RelaxationConfig集中控制：Symmetrix子进程显式SYMMETRIX_BACKEND=cpu，覆盖父环境auto/CUDA；AIRSS与TCSP共享此规则。现有device=cpu纳入冻结配置哈希，无新schema或Workflow阶段。ap_start记录请求后端，不能据此冒充实际native加载证明；真实CPU单点由selected_backend核对。torch_sim设备/批处理保持原规则。

### 2026-11-09：Symmetrix按device路由CPU/CUDA（取代同日固定CPU策略）

RelaxationConfig支持Symmetrix的cpu/cuda：CPU明确映射cpu；CUDA延迟调用Symmetrix现有backend_loader.select_backend，验证返回cuda后将具体selector传给AP子进程。无兼容GPU或选择不明确时报错，禁止退回CPU。不加载native扩展进行选择，不新增CLI原生selector参数。环境请求优先于父环境，进程日志记录具体selector。纯生成和准备子进程不解析GPU；执行器复用uses_cuda的本地单worker、Slurm GPU资源门槛。Symmetrix暂不支持cuda:N，torch_sim不变。

### 2026-11-11：CryoXplorer开发目录切换

新工作树位于/home/taokuijun/cryoxplorer，保留同名Python包和cryox入口，主程序/算法模块不改名、不改逻辑。
原airss-benchmark实验目录原位保留；只复制当前代码、必要静态模型/离线参考及测试基线，不搬迁运行记录。
Shell脚本按自身位置定位项目根，L5/L8重放读取原真实候选目录，结果和控制目录使用新根，避免改写历史数据。
GitHub远程改名必须以实际远端操作结果为准；仓库无法访问时保留原origin，不伪装已完成。
