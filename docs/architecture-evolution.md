# Architecture Evolution（项目架构演化）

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
| `progress.py` | 本地执行与只读 status --watch 共用的两条进度条、轮播、限频普通摘要 |
| `generation/registry.py`、`airss.py` | 延迟算法选择及 AIRSS seed 准备；不包含调度 |
| `relaxation/config.py` | Symmetrix/ASE/torch-sim 配置、能力参数和线程环境 |
| `slurm/{scheduler,execution,status}.py` | array 提交、调度查询与观测；不判断候选是否收敛 |
| `inputs.py`、`datasets/*` | 输入去重、来源快照；共享 schema 中唯一的 formula 规范化规则 |
| `evaluation/*` | 既有排序/匹配算法，读取明确 run 的已提交结果 |
| `locking.py` | 本地/Slurm 共用单写入者锁 |

没有通用 DAG、消息队列、插件管理框架或新的空占位包。新增算法只能提供实际需要的 generator 实现；
不能为了兼容旧调用重新引入 backend adapter、阶段 worker 和第二套执行路径。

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
<output>/<formula>/{<formula>.cell,generation/<native>.cell,generation-orig/<native>-orig.cell}
<output>/<formula>/relax/<backend>/<run_id>/{<native>.res,fail/,ap.log,run.json,summary.json,packed.res}
<control>/{run.json,inputs/,<formula>/{records/a<attempt>.json,progress.json,worker.log,.work/}}
```

2026-10-30 按用户要求恢复 L3_1000 的公开目录与 AIRSS 文件名；控制目录默认位于 output/.workflow/ID。
`--output-dir` 是结构根目录，`--run-dir` 是控制目录；两者同时支持本地和 Slurm，记录固定输出位置与 run_id。
只生成时没有 relax 目录。成功输出平铺于所选 backend/run_id，非收敛/无效结果及输入进入 fail；
summary 的 goal_reached 不把预算耗尽当成目标达成。packed.res 在停止/完成时从已提交成功记录重建，非每候选重写。
原始输入同时保留 generation 与 generation-orig；extxyz/轨迹显式开启。不恢复阶段 worker、plan 或 shard/chunk 发布。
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
