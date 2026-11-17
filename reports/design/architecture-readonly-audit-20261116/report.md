# CryoXplorer 当前工作树架构与执行流程只读审计

日期：2026-11-16；项目：`/home/taokuijun/cryoxplorer`。**仅分析，不实施。**

## 1. 审计结论与证据范围

现有软件适合作为**固定组成任务的多候选生成/机器学习势弛豫平台**的基础，具有真实实现的候选提交、恢复、并发控制与离线评价机制。它尚不是接受任意条件、输出任意组成的通用生成平台。最大的边界不是目录多或 JSON 多，而是 formula 同时承担任务标识、组成约束、目录索引、调度索引和评价分组职责。

Generator 只在准备阶段部分解耦：AIRSS 适配器返回 seed，由 AP search 执行真正生成；TCSP 适配器返回冻结 CELL 候选。二者并不共用“输入条件→Structure 列表”的计算接口。AP 同时管理科学子进程和候选准备子进程，内部命令/日志/RES 协议仍显著面向 AIRSSpy。

**可信证据边界：**逐文件读取当前 `src/`（42 个 Python 文件）、Generator 配置，检查 `scripts/`、测试和打包入口；AST/哈希清单共 97 个文件、13,276 行，见 [source-inventory.json](source-inventory.json)。行数包含注释空行。工作树有既有未提交修改；不能用 HEAD 代替工作树。分析依据本目录，不依据旧 `airss-benchmark` 或之前的 MatterGen 报告。第三方 AP/计算器内部实现不在本项目源码内，本报告只确认本项目实际传入的协议，不声称审查了外部优化器全部实现。

**本次未运行业务单元测试、生成、弛豫、Slurm 查询/提交或 DFT；没有安装或导入科学模型。** “已实现”表示源码中有可达实现；“测试覆盖意图”表示存在相应测试，不等于本次测试通过。唯一实际执行的检查是只读文本/AST、源文件哈希与报告链接核对。

## 2. 当前模块分层与架构图

```mermaid
flowchart TD
  CLI[cli.main / _workflow_main] --> INPUT[inputs.read_inputs / config.load_generator_config]
  CLI --> PREP[workflow.prepare_run]
  CLI --> LOCAL[execution.execute_local / LocalCpuSlots]
  CLI --> SLURM[slurm.execution.submit / scheduler.query_jobs]
  LOCAL --> WORKER[worker.main]
  SLURM --> WORKER
  WORKER --> WF[workflow.run_formula / _run_formula_locked]
  WF --> REG[generation.registry.prepare_generator]
  REG --> AIRSS[generation.airss.prepare_seed]
  REG --> TCSP[tcsp.preparation.prepare / TCSPGenerator.generate]
  WF --> FREEZE[generation.frozen.freeze_candidates]
  FREEZE --> AP[ap.execute / command]
  AP --> GWORK[generation.worker.main]
  GWORK --> REG
  AP --> EXT[外部 AP search / relax]
  EXT --> CALC[外部 buildcell / ASE / Symmetrix / torch_sim]
  WF --> RECORDS[records.commit_candidate / progress / checkpoint]
  RECORDS --> FILES[run.json / records / CELL / RES / summaries]
  CLI --> EVAL[evaluation.matching / selection]
  EVAL --> RECORDS
  CLI --> DATA[datasets benchmark / builder / reference / mp]
  DATA --> REF[本地参考 CIF 或显式 MP 查询]
```

| 层 | 职责与源码证据 | 框架/算法归属 |
|---|---|---|
| CLI、输入 | 延迟分派；formula/CSV 规范化、多 CSV 拆分、根目录预检、模式选择 | 通用管理，但输入契约强依赖 formula；[cli.py:106 `_workflow_main`](../../../src/cryoxplorer/cli.py#L106)、[inputs.py:9 `read_inputs`](../../../src/cryoxplorer/inputs.py#L9) |
| 配置 | YAML 允许字段/路径；RelaxationConfig 验证计算器、设备、线程与参数 | Generator 校验仅枚举 AIRSS/TCSP；弛豫 preset 特定；[config/generators.py:30 `load_generator_config`](../../../src/cryoxplorer/config/generators.py#L30)、[relaxation/config.py:14 `RelaxationConfig`](../../../src/cryoxplorer/relaxation/config.py#L14) |
| 任务准备 | 资源哈希、模式、输入冻结、不可变 run 描述、目录发布 | 通用管理混有 seed、TCSP topn、模型 prefix 等知识；[workflow.py:81 `prepare_run`](../../../src/cryoxplorer/workflow.py#L81) |
| 执行资源 | 本地 CPU slot；Slurm 数组、状态查询及提交限额 | 算法无关的执行框架，但 GPU 判断依赖弛豫配置；[execution.py:63 `execute_local`](../../../src/cryoxplorer/execution.py#L63)、[slurm/execution.py:42 `submit`](../../../src/cryoxplorer/slurm/execution.py#L42) |
| 公式 worker/循环 | 单 formula 锁、预算、恢复、准备/批次/终止条件 | 固定工作流执行内核；[worker.py:12 `main`](../../../src/cryoxplorer/worker.py#L12)、[workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360) |
| Generator | seed 与 candidates 两种准备协议 | AIRSS seed、TCSP 模板/BERTOS 专用科学逻辑；[generation/registry.py:20 `prepare_generator`](../../../src/cryoxplorer/generation/registry.py#L20) |
| AP 适配/监督 | 命令、环境、日志、超时、取消、子进程统计与退出判定 | 进程监督可复用，search/relax 与 RES/FIRE/BFGS 特定；[ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90) |
| Records | 不可变候选提交、产物身份与完整性、重建计数和汇总 | 存储/可靠性核心，RES 与 formula 布局耦合；[records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162) |
| 评价/筛选 | 指定 run 读取已提交结果，匹配参考、按原子焓排序 | 离线可选，结构匹配交 pymatgen；[evaluation/matching.py:175 `match_benchmark_csv`](../../../src/cryoxplorer/evaluation/matching.py#L175)、[evaluation/selection.py:30 `select_lowest_energy_structures`](../../../src/cryoxplorer/evaluation/selection.py#L30) |
| 数据与脚本 | 数据集、MP 参考、难度分级、历史导入、专项统计/图表 | 主循环之外；[datasets/builder.py:12 `build_dataset`](../../../src/cryoxplorer/datasets/builder.py#L12)、[datasets/benchmark.py:418 `build_benchmark`](../../../src/cryoxplorer/datasets/benchmark.py#L418)；scripts 清单见附录 |

## 3. 从用户输入到结果的真实主流程

```mermaid
flowchart TD
  A[cryox run] --> B[cli._workflow_args / _workflow_main]
  B --> C[read_inputs + validate_run_paths：所有 CSV 基础预检]
  C --> D[每 CSV prepare_run：冻结 run.json / seed / CSV]
  D --> E{执行方式}
  E --> L[execute_local：taskset + formula 子进程]
  E --> S[submit：worker.sbatch + sbatch array]
  L --> W[worker.main → run_formula]
  S --> W
  W --> R[单 formula 锁 → progress 重建 → verify_assets]
  R --> K{输入路径}
  K --> AIR[AIRSS：prepare_seed → _prepare_batch → AP search]
  K --> T[TCSP：freeze_candidates → AP prepare → generation.worker]
  K --> RE[Replay：读取冻结输入库]
  T --> TG[TCSP.generate → export_candidates → prepared.json → .prepared]
  TG --> F[_prepare_batch：从库复制 CELL]
  RE --> F
  F --> M{纯生成模式?}
  M -->|是| SYN[不启动优化，构造完成 outcome]
  M -->|否| REL[AP relax：inputs/*.cell + calculator options]
  AIR --> ING[_ingest：枚举输出、读取 RES 或标记 GENERATED]
  SYN --> ING
  REL --> ING
  ING --> COM[commit_candidate：intent → artifacts → terminal JSON]
  COM --> CK[checkpoint / summary / 停止条件]
  CK -->|下一批| K
  CK -->|完成| END[DONE / STOPPED / FAILED]
  END -. 用户单独调用 .-> MATCH[match 或 select：不自动执行]
```

### 3.1 输入和新 run

CLI 默认未指定 backend 时纯生成；显式 backend 启用生成+弛豫；replay 必须指定 backend，`--generate-only` 与 backend 冲突。多 formula 同 run；多 CSV 在 CLI 逐一建 run，本地按顺序执行；显式目录在多 CSV 时作为容器。默认根为 CSV 实际父目录，其次显式 AIRSS seed 父目录（非 replay），再为启动目录。run_id 同用于两个默认目录。`--dry-run` 不是零写入：新 run 仍已创建并冻结输入，只跳过计算或预览提交。[cli.py:106 `_workflow_main`](../../../src/cryoxplorer/cli.py#L106)、[cli.py:243 `_execute_run`](../../../src/cryoxplorer/cli.py#L243)

`prepare_run` 读输入/校验配置，查 AP 可执行文件，校验模型/模板库，哈希 CSV、模型和 Generator 资源，保存有效配置到 spec，再临时目录整体 rename 发布控制 run。CLI 前置基础预检并未提前完成所有未来运行检查；多 CSV 不是跨 run 事务。恢复只读冻结路径/配置，不重新推断根。Python 直接 `prepare_run(generate_only=False)` 的默认与 CLI 不同，多 CSV 直接 API 也仍合并解析：这是两个入口的现存语义差异。[workflow.py:81 `prepare_run`](../../../src/cryoxplorer/workflow.py#L81)、[inputs.py:9 `read_inputs`](../../../src/cryoxplorer/inputs.py#L9)

### 3.2 AIRSS 与 TCSP

AIRSS `prepare_seed` 替换模板 `#FORMULA`。Workflow 先发布一份公式 seed，随后每个 search 批次再准备 seed；AP 以 `ap run search --seed FORMULA --nmax SIZE` 调用外部 AIRSSpy；纯生成增加 `--build-only`，否则带 `--code ml` 和计算器参数。所以 AIRSS 的真正随机生成不在本项目 registry 内。[generation/airss.py:6 `prepare_seed`](../../../src/cryoxplorer/generation/airss.py#L6)、[workflow.py:319 `_prepare_batch`](../../../src/cryoxplorer/workflow.py#L319)、[ap.py:61 `command`](../../../src/cryoxplorer/ap.py#L61)

TCSP 在独立的准备子进程内按本地数据库匹配匿名计量、元素嵌入距离排序、BERTOS 氧化态筛选、模板/映射枚举，再用 `replace_species` 同时替换，校验组成和几何。保留上游第一行跳过、自匹配跳过和不支持回退显式拒绝的行为；不能把这些当平台策略。生成完整有限池以后才截断 `num_structures`，按序导出 CELL；每个结构往返 ASE/CELL 做晶格、位点物种和周期坐标校验，可不输出 metadata。BERTOS 在同一 predictor 内懒加载并复用，但跨 formula 准备进程不共享模型。[generation/tcsp/core.py:107 `TCSPGenerator`](../../../src/cryoxplorer/generation/tcsp/core.py#L107)、[generation/tcsp/bertos.py:11 `BertosPredictor`](../../../src/cryoxplorer/generation/tcsp/bertos.py#L11)、[generation/tcsp/preparation.py:15 `prepare`](../../../src/cryoxplorer/generation/tcsp/preparation.py#L15)、[generation/tcsp/export.py:12 `export_candidates`](../../../src/cryoxplorer/generation/tcsp/export.py#L12)

候选准备结果返回 `kind/cells/resource_sha256/generated_count`，`generation.worker` 原子写 prepared.json，父进程验证后 `.preparing` rename 成 `.prepared`。准备成功不再重新采样；未冻结中断则重做，不能从模型内部推理步骤继续。[generation/worker.py:11 `main`](../../../src/cryoxplorer/generation/worker.py#L11)、[generation/frozen.py:52 `freeze_candidates`](../../../src/cryoxplorer/generation/frozen.py#L52)

### 3.3 弛豫、收集和后续任务

有限库与 replay 都由 `_prepare_batch` 创建 `.work/*.cell` 及 `.work/inputs/*.cell`，以 `ap run relax --cell inputs/*.cell` 消费。AIRSS 搜索由 AP 在一个 search 调用内部生成并弛豫。`RelaxationConfig.command_options/environment` 传 FIRE/BFGS、fmax、最大迭代、压力、线程和设备相关参数；科学优化器/势函数由外部 AP/ASE/Symmetrix/torch_sim 提供。本项目没有新的优化器或 DFT 求解器。[workflow.py:319 `_prepare_batch`](../../../src/cryoxplorer/workflow.py#L319)、[relaxation/config.py:14 `RelaxationConfig`](../../../src/cryoxplorer/relaxation/config.py#L14)、[ap.py:61 `command`](../../../src/cryoxplorer/ap.py#L61)

`_ingest` 不把退出码 0 当收敛：校验 RES 完整性/显式收敛、组成与任务 formula。CONVERGED/NONCONVERGED/INVALID/GENERATION_FAILED/GENERATED 是候选终态；DONE/STOPPED/FAILED 是公式执行状态，语义不同。达到尝试数即可 DONE，甚至全不收敛；TCSP 用尽少于上限的候选池也可 DONE。RES TITL 对应的 `energy_ev` 被筛选模块按 AIRSS 焓解释，不应随意宣传成通用所有计算器的能量元数据。[workflow.py:242 `_ingest`](../../../src/cryoxplorer/workflow.py#L242)、[workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360)、[records.py:84 `parse_res`](../../../src/cryoxplorer/records.py#L84)、[evaluation/selection.py:16 `RankedStructure`](../../../src/cryoxplorer/evaluation/selection.py#L16)

公开布局：`OUTPUT/FORMULA/generation/*.cell`，`relax/BACKEND/RUN_ID/*.res`；失败终态进入 fail/，按 keep 选项复制轨迹。控制目录持 run.json、inputs、公式 records/progress、worker.log、准备库和在途 work。结构根下还存在 `.workflow/.owners`、`.workflow/.locks`，这是跨 run 发布所有权/锁，不是被取消的默认控制目录。[records.py:132 `formula_paths`](../../../src/cryoxplorer/records.py#L132)、[records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162)、[workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360)

后续 `select` 只排名已验证 CONVERGED，按每原子焓+ID 排序；`match` 按 formula/reference/stage 比较，relax 只取 CONVERGED，generation 取已提交输入；异常输出 unknown，不并入几何负例。success.csv 收录成功分组内的各候选行，不只命中行；复制结构则只复制真正命中者。没有自动触发后续训练、DFT、迭代搜索或主动学习。[evaluation/matching.py:175 `match_benchmark_csv`](../../../src/cryoxplorer/evaluation/matching.py#L175)、[evaluation/matching.py:371 `write_match_split_csv`](../../../src/cryoxplorer/evaluation/matching.py#L371)、[evaluation/matching.py:393 `save_matched_structures`](../../../src/cryoxplorer/evaluation/matching.py#L393)

## 4. 核心和辅助机制的插入关系

```mermaid
sequenceDiagram
 participant U as CLI/执行器
 participant W as formula worker/Workflow
 participant G as prepare或AP科学进程
 participant R as Records/文件系统
 U->>R: 预检、spec/输入快照、资源身份
 U->>W: 本地CPU槽 / Slurm数组索引
 W->>R: formula lock、已提交记录重建、assets校验、owner lock
 opt 有限候选生成
 W->>G: bounded prepare（日志/超时/取消）
 G->>R: CELL、资源哈希、prepared.json最后写入
 W->>R: 校验并冻结.prepared
 end
 loop 每批或恢复批
 W->>R: batch.json、输入副本、在途hash
 W->>G: search或relax；生成库纯生成可跳过AP
 G->>R: process.json / 原生日志 / CELL、RES / exit.json
 W->>R: RES与组成验证
 W->>R: 发布锁、持久intent、产物、候选JSON最后提交
 W->>R: progress缓存、relax汇总；统计预算/终止
 end
 U->>R: status/watch读取缓存；match/select另行校验commits
```

## 5. 最小核心之外的额外功能全清单

标记：**基**=既定存储/执行合同的正确性基础；**可**=按命令或配置选择；**增**=可靠性/管理/性能增强，当前实现可能无关闭开关。“可复用”不等于可以删除校验。N=每公式候选数，B=批数，F=formula 数，S=待校验文件总字节数，R=生成资源字节数，P=轮询次数。下表均为静态确认。

| 功能、状态 | 源码/入口与触发 | 频率与阶段 | 必要性 | 文件/计算/进程成本 | 耦合/复用 |
|---|---|---|---|---|---|
| 输入规范化、去重：实现 | [inputs.py:9 `read_inputs`](../../../src/cryoxplorer/inputs.py#L9) | CLI预检+prepare，各一次；CSV内部 | 基 | CSV读/哈希，集合排序约 O(rows log rows) | 去重的是 formula，不是结构；固定组成耦合 |
| 多CSV基础预检与任务拆分：实现 | [cli.py:106 `_workflow_main`](../../../src/cryoxplorer/cli.py#L106) | 新命令一次，逐CSV | 增 | 重复读输入；跨目标嵌套检查；无跨run回滚 | CLI与直接API语义分叉 |
| 路径安全与拒绝覆盖：实现 | [workflow.py:51 `validate_run_paths`](../../../src/cryoxplorer/workflow.py#L51)、[records.py:145 `artifact_path`](../../../src/cryoxplorer/records.py#L145) | 准备及每产物访问 | 基 | exists/lstat/父路径遍历 | 可复用，formula层级约束固定 |
| 不可变run配置/hash：实现 | [records.py:62 `read_run`](../../../src/cryoxplorer/records.py#L62)、[workflow.py:81 `prepare_run`](../../../src/cryoxplorer/workflow.py#L81) | 创建一次，读取多次 | 基 | JSON解析、canonical/hash；CSV行与库清单可使manifest变大 | hash不是恶意篡改认证，也不是完整环境锁 |
| CSV/seed快照与资源hash：实现 | [workflow.py:207 `verify_assets`](../../../src/cryoxplorer/workflow.py#L207) | 建run、每公式启动/恢复 | 增 | O(S+R)，冻结CSV/seed写盘 | 可复用；未覆盖所有第三方二进制/源码 |
| 运行中模型变更检测：实现 | [workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360) 内check_models | 每循环stat，有变化再hash | 增 | O(asset文件数×B)+变化时R；invalidated.json | 统计指纹不是持续逐字节监控 |
| 软件版本与AP启动器hash：部分复现 | [workflow.py:81 `prepare_run`](../../../src/cryoxplorer/workflow.py#L81) | 每run | 增 | importlib.metadata查询+启动器hash | 未形成环境lock、GPU驱动快照或通用随机种子合同 |
| 单formula writer锁：实现 | [workflow.py:347 `run_formula`](../../../src/cryoxplorer/workflow.py#L347)、[locking.py:26 `file_lock`](../../../src/cryoxplorer/locking.py#L26) | 每公式全程 | 基 | flock、保留锁文件、锁持有到结束 | 可复用；仅约束遵守协议进程 |
| 跨run结构owner/发布锁：实现 | [workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360)、[records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162) | 公式初次拥有+每候选提交 | 基 | owner JSON、锁等待 | 防两个run先prepare后抢同一输出；不能删作重复formula锁 |
| 候选发布intent与原子提交：实现 | [records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162) | 每候选 | 基 | 产物hash、pending JSON、产物写、末尾终态JSON、删除intent | 恢复同一事务；不是跨候选/跨run事务 |
| 原子写/fsync：实现但非全存储事务 | [records.py:41 `atomic_bytes`](../../../src/cryoxplorer/records.py#L41) | 每JSON/二进制原子写 | 基 | temp文件、flush/fsync、replace | 未fsync父目录；不承诺断电后目录事务强持久性 |
| 终态产物校验：实现 | [records.py:252 `validate_commit`](../../../src/cryoxplorer/records.py#L252)、[records.py:84 `parse_res`](../../../src/cryoxplorer/records.py#L84) | 重建、读取、重复提交、筛选评价 | 基 | 文件hash O(S)、RES解析 | RES协议耦合；不是通用结构格式验证器 |
| 计数重建：实现 | [records.py:299 `progress`](../../../src/cryoxplorer/records.py#L299) | 公式启动/恢复；Slurm核对DONE等 | 基 | 扫records+产物hash；每候选内部可能重复read_run | 不每次UI刷新都做全量重建 |
| 进度缓存与wall预算：实现但缓存非纯UI | [records.py:310 `checkpoint`](../../../src/cryoxplorer/records.py#L310)、[workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360) | 阶段、批次、终态 | 增/部分执行输入 | progress.json反复写；恢复wall_seconds来自缓存 | 活动是UI-only，但时间预算恢复会消费缓存；损坏回退AP耗时遗漏部分准备开销 |
| relax摘要与packed.res：实现 | [records.py:310 `checkpoint`](../../../src/cryoxplorer/records.py#L310) | 非纯生成checkpoint；终态打包 | 增 | run.json+summary.json重复spec；终态扫records并串接收敛RES | AIRSS格式专用；大spec×检查点会放大写入 |
| 候选准备隔离：实现 | [generation/worker.py:11 `main`](../../../src/cryoxplorer/generation/worker.py#L11)、[ap.py:61 `command`](../../../src/cryoxplorer/ap.py#L61) | candidates首次未冻结准备 | 增 | 一次Python子进程/公式、stdout日志 | native内存隔离有用；同sys.executable限制跨环境算法 |
| 候选冻结：实现 | [generation/frozen.py:52 `freeze_candidates`](../../../src/cryoxplorer/generation/frozen.py#L52) | 首次成功准备与每次恢复 | 基于可重复身份 | 候选hash、prepared.json、rename、冻结库长期占盘 | 不保证模型内部推理断点；可复用有限池 |
| 冻结候选去重：仅身份去重 | [generation/frozen.py:12 `read_prepared`](../../../src/cryoxplorer/generation/frozen.py#L12) | 每次读取冻结库 | 基 | path集合检查，O(N)+hash | 拒绝重复path，不做几何等价结构去重 |
| 在途批次恢复/重放：实现 | [workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360)、[workflow.py:242 `_ingest`](../../../src/cryoxplorer/workflow.py#L242) | .work存在/未完成RES | 基 | 再校验、重建inputs、再启动AP；完成候选跳过 | 不是优化器momentum或采样timestep checkpoint |
| 准备期超时复用候选预算：实现 | [generation/frozen.py:52 `freeze_candidates`](../../../src/cryoxplorer/generation/frozen.py#L52)、[ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90) | 整个候选准备一次，size=1 | 增 | 整池准备受candidate_timeout×1和剩余formula预算约束 | 新重型模型可能在形成首个冻结池前超时；不是每候选各有600秒 |
| 预算/尝试数停止：实现 | [workflow.py:29 `RunOptions`](../../../src/cryoxplorer/workflow.py#L29)、[workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360) | 循环及AP轮询 | 基 | 常数计数；time_budget用monotonic+已有cache | 每formula独立，不是全run全局时间预算 |
| 异常/空生成/不收敛分类：实现 | [workflow.py:242 `_ingest`](../../../src/cryoxplorer/workflow.py#L242)、[ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90) | 每批/每候选 | 基 | 原始失败文件、GENERATION_FAILED记录 | 正常不收敛不等于环境错误；日志正则可能漏掉新后端错误 |
| 有界子进程/取消/清理：实现 | [ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90)、[execution.py:63 `execute_local`](../../../src/cryoxplorer/execution.py#L63) | AP/prepare每次执行 | 基/增 | 每约0.1s读日志与/proc；SIGTERM后5s SIGKILL | Linux /proc/killpg特定；未实测未来外部子进程树 |
| 资源使用统计：部分 | [ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90) | 每执行子进程 | 增 | RUSAGE_CHILDREN CPU差值、主PID RSS采样、日志 | RSS不是所有后代总峰值；每候选耗时按批均摊，不是独立计时 |
| 日志与活动展示：实现 | [progress.py:50 `ProgressDisplay`](../../../src/cryoxplorer/progress.py#L50)、[ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90) | worker/AP持续追加，UI限频 | 可/增 | worker.log、generation.log或ap.log；每轮缓存读取 | candidate模式UI仍称TCSP/AIRSS，展示耦合而非科学耦合 |
| 只读status/watch：实现但缓存依赖 | [slurm/status.py:12 `status`](../../../src/cryoxplorer/slurm/status.py#L12)、[progress.py:227 `watch_status`](../../../src/cryoxplorer/progress.py#L227) | 请求/约1s；调度查询缓存10s | 可 | F个progress/锁探测；有job时squeue+sacct子进程 | DONE缓存不在status中重建核实，不能当完整审计 |
| CPU槽位与线程环境：实现 | [execution.py:28 `LocalCpuSlots`](../../../src/cryoxplorer/execution.py#L28)、[relaxation/config.py:14 `RelaxationConfig`](../../../src/cryoxplorer/relaxation/config.py#L14) | 本地执行，按formula租槽 | 增 | taskset、CPU集合、线程池+进程 | 逻辑CPU非物理核；Linux工具依赖；不是AP原子批量并发 |
| GPU限制/Slurm资源：部分通用 | [execution.py:63 `execute_local`](../../../src/cryoxplorer/execution.py#L63)、[slurm/execution.py:42 `submit`](../../../src/cryoxplorer/slurm/execution.py#L42) | 每执行/提交 | 增 | workers校验、gres检查 | 依据relaxation uses_cuda；不能管理生成模型独立GPU需求 |
| Slurm数组/防重提交：实现 | [slurm/execution.py:42 `submit`](../../../src/cryoxplorer/slurm/execution.py#L42) | 显式run/resume提交 | 增 | submission锁、worker.sbatch、submissions JSON；数组块afterany链 | 每run独立；没有全CSV全局GPU/worker调度 |
| Slurm重试：有限手动触发 | [slurm/execution.py:42 `submit`](../../../src/cryoxplorer/slurm/execution.py#L42) | 再次显式提交时核计数 | 可 | 读取所有prior submissions、scheduler状态 | 无守护服务自动重提；外部sbatch成功与本地提交日志写入非原子 |
| JIT/模型缓存：特定实现 | [ap.py:28 `prepare_symmetrix_cache`](../../../src/cryoxplorer/ap.py#L28) | 每Symmetrix AP弛豫启动 | 增/后端要求 | 建缓存、权限探测、renameat2实际探针 | 不是所有算法共享缓存；不等于完全不重复加载模型 |
| 轨迹保留/失败副本：实现 | [records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162) | keep开启/失败候选 | 可/增 | extxyz/traj与fail CELL复制，占盘O(S) | 与公开唯一generation含义不同，不能直接当冗余删 |
| 参考匹配：实现 | [evaluation/matching.py:175 `match_benchmark_csv`](../../../src/cryoxplorer/evaluation/matching.py#L175) | 用户显式每参考/候选 | 可 | 完整commit校验、解析和StructureMatcher；开销依原子数/晶胞变换而变 | 无匿名跨组成命中；不反馈主循环 |
| formula阶段汇总/命中复制：实现 | [evaluation/matching.py:328 `match_summary`](../../../src/cryoxplorer/evaluation/matching.py#L328)、[evaluation/matching.py:393 `save_matched_structures`](../../../src/cryoxplorer/evaluation/matching.py#L393) | match命令末尾 | 可 | 排序、主CSV/分组CSV/summary、可选复制 | unknown独立，success分组与单候选命中不能混算 |
| Top-N收敛筛选：实现 | [evaluation/selection.py:30 `select_lowest_energy_structures`](../../../src/cryoxplorer/evaluation/selection.py#L30) | select或部分匹配API | 可 | 验证全部记录，O(N log N)排序；复制前逐字节比较 | 不做几何聚类，也不混排不同formula的焓 |
| 本地参考/MP补全：实现 | [datasets/reference.py:35 `prepare_reference_cifs`](../../../src/cryoxplorer/datasets/reference.py#L35)、[datasets/mp.py:22 `query_mp_documents`](../../../src/cryoxplorer/datasets/mp.py#L22) | dataset/getref显式调用 | 可 | CIF序列化、CSV、可选网络请求 | 普通run不要求MP；getref缺省可原位更新输入CSV，非纯只读 |
| 数据标准化验证：实现 | [datasets/schema.py:108 `validate_dataset`](../../../src/cryoxplorer/datasets/schema.py#L108)、[datasets/builder.py:12 `build_dataset`](../../../src/cryoxplorer/datasets/builder.py#L12) | dataset build/load | 可 | 解析参考/JSON、组成检查、CIF/CSV写入 | dataset支持system_id但run只用formula；非全目录事务 |
| Benchmark复杂度/分级：实现 | [datasets/benchmark.py:257 `analyze_structures`](../../../src/cryoxplorer/datasets/benchmark.py#L257)、[datasets/benchmark.py:348 `split_structures_by_difficulty`](../../../src/cryoxplorer/datasets/benchmark.py#L348) | benchmark显式命令 | 可 | 每参考对称性分析、排序、抽样/导出 | 不是工作流优先级；部分不合格样本continue而无逐项问题表 |
| 专项分析/可视化：实现为脚本 | `scripts/analyze_csp.py:analyze_task`、`report_csp_analysis.py`、`csp_formula_report.py` | 人工调用 | 可 | 结构特征、匹配/统计、Matplotlib绘图与CSV缓存 | 固定等级/报告口径，与公共match部分重叠；见脚本符号索引 |
| 历史导入/布局恢复：独立脚本实现 | `scripts/import_legacy_run.py:import_legacy_level`、`restore_workflow_layout.py:restore_layout` | 显式工具，主流程不调用 | 可 | 复制/校验全量文件，部分多进程；不应自动运行 | 两工具都用当前SCHEMA输出，但源格式/布局不同，见问题清单 |
| 检验模型/提交的辅助脚本：实现 | `scripts/validate_symmetrix_model.py`、`scripts/test_slurm_submission.sh` | 用户单独运行 | 可 | 可启动真实模型/提交，本次未运行 | 开发诊断，非默认主流程 |

### 5.1 成本中最容易遗漏的部分

- TCSP 读取数据库并逐行计算匿名计量；后续会为每个模板重复目标/模板 BERTOS 预测，无 formula 结果缓存。同价组映射排列数可按组阶乘乘积增长。topn 控制模板 formula 数，不直接控制候选总数；截断并不节省前面的完整推理。[generation/tcsp/core.py:107 `TCSPGenerator`](../../../src/cryoxplorer/generation/tcsp/core.py#L107)
- startup `progress` 对已提交 N 个记录全校验，`validate_commit` 内部可再次读 manifest/产物路径；manifest包含 CSV 行/库清单时，不能把开销仅写成 O(N) 的小常数。`match`会复用manifest，但普通Records路径不总是复用。[records.py:285 `candidate_records`](../../../src/cryoxplorer/records.py#L285)、[records.py:252 `validate_commit`](../../../src/cryoxplorer/records.py#L252)
- 每次 `checkpoint` 非纯生成均写派生 relax/run.json（含spec）和summary；日志、缓存与正确提交不是一回事，可以测量后优化缓存/派生汇总频率，但不能取消终态JSON与intent。
- TCSP `.prepared` 是可重放源，`.work/*.cell` 和 `inputs/*.cell` 为原生输出保留/重放服务，`generation/*.cell` 为公开提交，`fail/*.cell` 为失败诊断；对象身份可以相同，生命周期不相同。合并须先证明故障恢复合同仍成立。

## 6. 功能成熟度与“没有实现”的边界

**源码有完整路径、但本次未运行验证：** AIRSS/TCSP、生成/搜索/replay、本地/Slurm、锁/intent/commit、预算/SIGTERM恢复、match/select、dataset/benchmark、独立历史工具。

**部分实现：** 版本记录不等于完整复现环境；资源stats+hash不等于持续监控全部库；进度通常是派生缓存但恢复wall时间仍消费它；原子文件替换不是目录级事务；Slurm提交和本地日志之间存在事务窗口；GPU分配只覆盖弛豫配置；优化器/扩散内部状态没有恢复。

**当前源码未发现可达实现：** 通用条件对象/无条件生成CLI、MatterGen/Flow Matching registry、混合组成自动重分组与候选级组成身份、模型训练/在线主动学习、自动后处理触发器、主循环几何去重、自动DFT流水线、跨run调度器、自动迁移所有旧schema、完整依赖锁或统一随机种子设置。它们不是“已有但没写文档”。

文档字符串/名称不能当能力证据：`progress.tcsp` 实际依据 candidates kind；`energy_ev` 在下游被解释为焓；history success-target/max_attempts 回退仍在代码中；并非所有声明的职责分离都已经完全落实。

## 7. 架构问题与扩展耦合，按影响排序

严重程度指影响正确性/扩展的范围，不表示已经复现生产事故。

| 等级 | 实际证据与问题 | 影响与最小方向 |
|---|---|---|
| 高：模型输入语义 | [cli.py:33 `_workflow_args`](../../../src/cryoxplorer/cli.py#L33) 必需formula/CSV；[inputs.py:9 `read_inputs`](../../../src/cryoxplorer/inputs.py#L9) reduced formula去重；[generation/worker.py:11 `main`](../../../src/cryoxplorer/generation/worker.py#L11) 传formula；[records.py:132 `formula_paths`](../../../src/cryoxplorer/records.py#L132) 目录按formula；[workflow.py:242 `_ingest`](../../../src/cryoxplorer/workflow.py#L242) 校验结果组成 | chemical-system、属性、无条件模式不能只注册Generator解决；先限定固定组成适配，若真正支持自由生成再分离任务身份与候选组成 |
| 高：组成检查不统一 | [workflow.py:242 `_ingest`](../../../src/cryoxplorer/workflow.py#L242) 仅非generate分支比任务组成；[records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162) raw仅要求非空普通文件；导出按实际结构formula命名 | 错组成候选纯生成可能归在错误formula目录，后续弛豫INVALID、matching组成负例；通用边界需显式候选组成校验/记录，不应伪造formula |
| 高：生成计算资源与弛豫配置混合 | [cli.py:106 `_workflow_main`](../../../src/cryoxplorer/cli.py#L106) 纯生成构造ase:unused；[execution.py:63 `execute_local`](../../../src/cryoxplorer/execution.py#L63)/[slurm/execution.py:42 `submit`](../../../src/cryoxplorer/slurm/execution.py#L42) 从relaxation判断CUDA；[ap.py:61 `command`](../../../src/cryoxplorer/ap.py#L61) prepare用sys.executable | 生成GPU可能抢占/无gres、异环境依赖无法直接导入；需最小生成资源前置校验/解释器边界，不新增调度器 |
| 高：通用candidates仍含TCSP政策 | [workflow.py:81 `prepare_run`](../../../src/cryoxplorer/workflow.py#L81) kind=candidates即注入topn=10；[config/generators.py:30 `load_generator_config`](../../../src/cryoxplorer/config/generators.py#L30) 仅枚举两算法；[generation/registry.py:26 `generator_assets`](../../../src/cryoxplorer/generation/registry.py#L26) 只有TCSP assets | 新算法至少改registry+配置，当前还得改Workflow准备段；topn应归专属配置，而非所有候选生成共有语义 |
| 中高：提交事务外部窗口 | [slurm/execution.py:42 `submit`](../../../src/cryoxplorer/slurm/execution.py#L42) 先submit_job后write_json submission | sbatch成功而日志写失败可能留下未知运行job；不宜宣称exactly-once提交。需要专项失败注入验证，再评估最小提交intent方案 |
| 中：状态非完全无缓存依赖 | [slurm/status.py:12 `status`](../../../src/cryoxplorer/slurm/status.py#L12) 信任DONE缓存；[workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360) 恢复wall_seconds从缓存读取 | UI DONE不代表校验产物；篡改/损坏缓存可能影响观察或剩余预算。可分开观察状态与完整核验、明确时间预算合同 |
| 中：发布持久性边界 | [records.py:41 `atomic_bytes`](../../../src/cryoxplorer/records.py#L41) fsync文件但未fsync父目录；[workflow.py:81 `prepare_run`](../../../src/cryoxplorer/workflow.py#L81) check存在后rename；advisory锁只覆盖参与者 | 支持进程中断不等于断电/任意外部writer安全；属于待验证风险，不宣称复现。应补故障模型与非覆盖竞态测试 |
| 中：协议绑定 | [ap.py:61 `command`](../../../src/cryoxplorer/ap.py#L61) command固定search/relax/code ml；[ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90) FIRE/BFGS与错误正则；[records.py:84 `parse_res`](../../../src/cryoxplorer/records.py#L84) ML REM标志必需 | 新生成器只要输出CELL可复用，但非AP优化后端难直接接；Flow采样日志不应被当AP优化证据。首期不动结果协议，延后非AP后端适配 |
| 中：残留旧合同 | [records.py:79 `structure_limit`](../../../src/cryoxplorer/records.py#L79) max_attempts回退；Workflow target_successes/time_budget_seconds分支；[config/generators.py:15 `tcsp_resource_paths`](../../../src/cryoxplorer/config/generators.py#L15) root-only回退 | 新run生成的是新计数协议，内部仍保留旧规则；不能说没有兼容逻辑。去留先审计fixture/历史读取需求，不自动删除 |
| 中：历史工具能力边界 | `scripts/restore_workflow_layout.py:restore_layout` 读取schema1并以当前SCHEMA发布imported副本；`import_legacy_run.py`从旧generation/relax树导入；[records.py:62 `read_run`](../../../src/cryoxplorer/records.py#L62)只收schema3 | 两种工具是独立显式转换入口，产物可供评价但不允许执行resume；不是旧schema自动兼容。应准确说明源格式和复制/标题身份变更，不自动调用 |
| 中：重复实现与统计口径 | `scripts/analyze_csp.py:verify_record` 重写部分Records验证；`csp_formula_report.py:classify_formula` 可将未收敛可解析端点算命中；公共match relax只CONVERGED | 专项报告不能与公共match结果无解释混合；抽取只读验证共用入口前应锁定口径，避免改变已有科学结果 |
| 低中：职责/开销集中 | [records.py:310 `checkpoint`](../../../src/cryoxplorer/records.py#L310) 同时进度缓存、完整spec派生summary、终态packed.res；CLI与prepare_run重复输入/路径检查 | 不是所有重复都无用；应保持前置检查+执行时再验证，仅优化相同文件的重复解析与派生写频率 |
| 低：可复用工具位置/UI | 通用CELL exporter位于tcsp/；[progress.py:50 `ProgressDisplay`](../../../src/cryoxplorer/progress.py#L50) 将candidates称TCSP、seed称AIRSS | 影响新算法接入理解与显示；机械共享导出与中立标签足够，不需要插件基类/DAG |
| 数据质量：独立工具 | [datasets/benchmark.py:257 `analyze_structures`](../../../src/cryoxplorer/datasets/benchmark.py#L257) 异常continue、[datasets/benchmark.py:48 `fetch_from_mp`](../../../src/cryoxplorer/datasets/benchmark.py#L48) 批次错误continue；[datasets/reference.py:332 `_json_object`](../../../src/cryoxplorer/datasets/reference.py#L332) 坏metadata回退空对象 | 统计输入可能缩减/丢metadata信息；与主loop异常记账不同。应输出逐项issues，而不是据其数量推断全部来源有效 |

特别说明：**不同组成候选不能按现有主流程无缝混入一个 formula。** 相同 reduced composition 的不同晶胞倍数在组成校验上允许，实际匹配由 StructureMatcher 处理；不同化学计量/元素组合需要各自任务、参考和分组。不能把 formula 换成任意字符串就解决，因为化学解析、排序/选能、路径和评价仍有组成假设。

## 8. 数据、脚本与主流程之外的其他真实路径

1. `dataset build`可从已有CIF/输入结构/本地目录补全，只有显式from_mp才联网。`getref`缺省output_csv等于input_csv，可以更新原CSV；本审计没有执行。标准数据的system_id等字段不会转化为worker任务身份。[datasets/reference.py:106 `get_mp_references_structure`](../../../src/cryoxplorer/datasets/reference.py#L106)、[datasets/schema.py:108 `validate_dataset`](../../../src/cryoxplorer/datasets/schema.py#L108)
2. `benchmark`评分是 `log2(n_atoms+1)+1.5*n_elements+2*log2(n_inequivalent_sites+1)+晶系惩罚`。默认四文件平衡切分是排序后四等分标签L1/L3/L5/L8；显式levels路径另有八分位抽样。两条划分不是同一统计合同，且n_atoms取输入cell，不自动意味着原胞。[datasets/benchmark.py:242 `calculate_complexity_score`](../../../src/cryoxplorer/datasets/benchmark.py#L242)、[datasets/benchmark.py:298 `select_structures`](../../../src/cryoxplorer/datasets/benchmark.py#L298)、[datasets/benchmark.py:348 `split_structures_by_difficulty`](../../../src/cryoxplorer/datasets/benchmark.py#L348)
3. `scripts/analyze_csp.py`做多容差/两阶段匹配、特征和任务清单；还维护manifest来源/代码哈希与每任务shard，重跑跳过已有shard，使用ProcessPoolExecutor并行分析；这是离线分析缓存与任务恢复，不是Workflow候选恢复。`report_csp_analysis.py`做区间/汇总/绘图/报告；`csp_formula_report.py`重用保存结果、原胞/对称性/组成熵、多样性代理及相关统计，不是StructureMatcher几何去重。`scripts/analysis/`含TCSP原始基线捕获、禁止CHGNet的观测和结果比较，用于科研对照，不由run自动调用。
4. `import_legacy_run.py`独立指定历史来源，复制后提交read-only imported run；`restore_workflow_layout.py`锁定历史公式/检查调度器后复制旧schema布局。它们不是正常resume的隐式分支。不能因为存在工具就宣称任意旧run都可恢复。
5. shell launcher含本机环境、历史归档、实验CSV/模型路径，属于具体实验入口，不是通用配置系统；检查run.json存在时可选择resume，与核心run拒绝隐式恢复不冲突。模型验证/Slurm测试脚本可能执行真实计算/提交，不属于只读入口，未运行。
6. `scripts/download_mp_references.py`仍是独立入口；scheduler存在未被生产路径调用的 `_write_json` 辅助函数。不能只按旧式名字批量清理，先用调用/测试证据识别。

## 9. 是否需要重构，怎样最小改动

### 9.1 必须先明确的能力选择

- **只扩展固定formula生成器**：现有candidates/freeze/replay足够作基础。移出topn专用政策、扩展配置校验和assets、共享CELL导出、独立生成资源验证即可。无需修改锁、提交顺序或公式循环，不需要新DAG、状态机和调度器。
- **支持无条件/属性条件/混合组成输出**：现有formula合同是实质性限制，需要未来明确任务身份与候选组成、生成输出路由、按组成评价/参考和筛选语义。不能仅在registry增加名字或先写假formula。是否实施应作为下一阶段单独决策，本次不设计/引入新框架。
- **MatterGen/Diffusion/Flow Matching**：平台只应接收经校验候选及必要来源身份，内部轨迹/latent/打分为可选附件；是否能按formula调用取决于模型本身，不是框架可以自动补出的能力。

### 9.2 建议优化（先测量，非本次执行）

优先测量大manifest重复解析、每公式重复资源hash/模型加载、checkpoint派生写、TCSP重复价态预测/全池截断成本；选择保持科学顺序和输入身份的优化。集中共享Records验证供离线脚本使用；给缓存、统计口径、历史工具兼容边界以明确说明。再评估Slurm提交窗口与生成GPU资源校验的最小可靠性补强。不要为了统一接口复制优化器或重写上游生成算法。

### 9.3 应保留

保留一公式一writer、JSON终态为提交事实、发布intent、输入/模型hash、结果显式收敛校验、坏数据unknown分类、CPU槽、取消与进程清理、有限候选冻结、显式run选择以及普通任务离线可运行。保持AP计算、Workflow循环、Records提交分工；不把元数据、日志、冻结、恢复无差别删作“非核心冗余”。

## 10. 验证范围、测试证据与限制

已有测试可看到 records 发布冲突/哈希/符号链接、Workflow SIGTERM/时间预算、TCSP准备失败和冻结恢复、matching异常分组、Slurm UNKNOWN防重与重试限额等用例。完整测试函数及位置收录 source-inventory.json；它们只是本次静态审阅的覆盖意图。**本次没有运行这些测试，不沿用历史403项通过等数字作为当前证据。**

本次实际检查：全部纳入文件可读取，Python可AST解析；建立每文件SHA-256、符号/行号、import清单；报告所有源码符号引用自动定位并核对；交付前再次比较这些文件哈希，确认未改变既有源码、配置、脚本、测试。没有枚举/改写实验结构，不以文件mtime选择run，不启动任何任务。

源码可以证明功能路径和复杂度，不能证明当前驱动、外部AP版本、共享文件系统故障、真实模型质量/速度和未来新算法行为。报告问题中的竞态/持久性风险是静态推断，需专项故障注入后才可声称已复现。

## 附录 A：完整源码/辅助脚本索引

索引由本次工作树AST生成，含类/函数起止行与导入，见 source-inventory.json；下表逐文件列出覆盖范围。实验数据与模型二进制不纳入读取。

| 源文件 | 行数 | 顶层/内部符号定位 |
|---|---|---|
| [AGENTS.md](../../../AGENTS.md) | 64 | 入口/配置/导出 |
| [pyproject.toml](../../../pyproject.toml) | 31 | 入口/配置/导出 |
| [scripts/__init__.py](../../../scripts/__init__.py) | 1 | 入口/配置/导出 |
| [scripts/analysis/compare_tcsp_generation.py](../../../scripts/analysis/compare_tcsp_generation.py) | 143 | write_json:24, similarity_matches:31, selection_matches:39, compare:46 |
| [scripts/analysis/tcsp_unrelaxed_baseline.py](../../../scripts/analysis/tcsp_unrelaxed_baseline.py) | 363 | sha256:37, write_json:45, locate_hooks:51, forbid_chgnet:75, validate_structure:90, Capture:131, compare_reference:214, run:241, main:340；其余见JSON |
| [scripts/analyze_csp.py](../../../scripts/analyze_csp.py) | 312 | write_json:45, write_csv:49, read_candidate:59, features:67, evaluate:95, verify_record:111, analyze_task:150, prepare:234, main:260 |
| [scripts/csp_formula_report.py](../../../scripts/csp_formula_report.py) | 535 | classify_formula:22, reference_features:35, descriptor_diversity:53, build_formula_features:64, formula_summary:104, within_level_correlation:117, audit_sources:125, quantitative_tables:165, formula_figures:213；其余见JSON |
| [scripts/download_mp_references.py](../../../scripts/download_mp_references.py) | 150 | download_mp_references:17, main:119 |
| [scripts/import_legacy_run.py](../../../scripts/import_legacy_run.py) | 180 | import_legacy:18, import_legacy_level:26, _import_selected:43, _import_formula:102, main:157 |
| [scripts/relax_L5_1000_local.sh](../../../scripts/relax_L5_1000_local.sh) | 51 | 入口/配置/导出 |
| [scripts/relax_L8_1000_local.sh](../../../scripts/relax_L8_1000_local.sh) | 51 | 入口/配置/导出 |
| [scripts/report_csp_analysis.py](../../../scripts/report_csp_analysis.py) | 768 | percentage:30, wilson:34, table:43, eligible_rows:58, task_outcome:62, summarize:73, diagnostic_tables:142, figures:182, select_cases:301；其余见JSON |
| [scripts/restore_workflow_layout.py](../../../scripts/restore_workflow_layout.py) | 169 | restore_layout:19, main:160 |
| [scripts/run_local.sh](../../../scripts/run_local.sh) | 44 | 入口/配置/导出 |
| [scripts/test_slurm_submission.sh](../../../scripts/test_slurm_submission.sh) | 13 | 入口/配置/导出 |
| [scripts/validate_symmetrix_model.py](../../../scripts/validate_symmetrix_model.py) | 55 | parse_args:14, main:23 |
| [src/cryoxplorer/__init__.py](../../../src/cryoxplorer/__init__.py) | 1 | 入口/配置/导出 |
| [src/cryoxplorer/__main__.py](../../../src/cryoxplorer/__main__.py) | 6 | 入口/配置/导出 |
| [src/cryoxplorer/ap.py](../../../src/cryoxplorer/ap.py) | 206 | prepare_symmetrix_cache:28, command:61, active_process:80, execute:90 |
| [src/cryoxplorer/cli.py](../../../src/cryoxplorer/cli.py) | 286 | build_parser:24, _workflow_args:33, _workflow_main:106, _execute_run:243, main:257 |
| [src/cryoxplorer/config/__init__.py](../../../src/cryoxplorer/config/__init__.py) | 1 | 入口/配置/导出 |
| [src/cryoxplorer/config/airss.yaml](../../../src/cryoxplorer/config/airss.yaml) | 1 | 入口/配置/导出 |
| [src/cryoxplorer/config/generators.py](../../../src/cryoxplorer/config/generators.py) | 72 | tcsp_resource_paths:15, load_generator_config:30 |
| [src/cryoxplorer/config/ref_seed.cell](../../../src/cryoxplorer/config/ref_seed.cell) | 4 | 入口/配置/导出 |
| [src/cryoxplorer/config/tcsp.yaml](../../../src/cryoxplorer/config/tcsp.yaml) | 7 | 入口/配置/导出 |
| [src/cryoxplorer/datasets/__init__.py](../../../src/cryoxplorer/datasets/__init__.py) | 12 | 入口/配置/导出 |
| [src/cryoxplorer/datasets/benchmark.py](../../../src/cryoxplorer/datasets/benchmark.py) | 458 | fetch_from_mp:48, read_from_csv:111, _read_metadata_csv:119, _load_reference_from_row:174, _csv_text:188, _resolve_metadata_rows:200, _records_dataframe:223, _record_sort_key:237, calculate_complexity_score:242；其余见JSON |
| [src/cryoxplorer/datasets/builder.py](../../../src/cryoxplorer/datasets/builder.py) | 43 | build_dataset:12 |
| [src/cryoxplorer/datasets/cli.py](../../../src/cryoxplorer/datasets/cli.py) | 109 | parse_args:19, validate_args:47, main:64 |
| [src/cryoxplorer/datasets/dataset_cli.py](../../../src/cryoxplorer/datasets/dataset_cli.py) | 70 | parse_args:15, main:29, getref_main:46 |
| [src/cryoxplorer/datasets/mp.py](../../../src/cryoxplorer/datasets/mp.py) | 95 | normalize_material_id:17, query_mp_documents:22, index_mp_structures:46, select_mp_structure:64, document_value:84, normalize_energy:89 |
| [src/cryoxplorer/datasets/reference.py](../../../src/cryoxplorer/datasets/reference.py) | 349 | ReferenceIssue:25, prepare_reference_cifs:35, get_mp_references_structure:106, _prepare_flat_rows:133, _resolve_from_mp:171, _publish_reference:218, _find_user_reference:254, _row_number:264, _read_cif:271；其余见JSON |
| [src/cryoxplorer/datasets/schema.py](../../../src/cryoxplorer/datasets/schema.py) | 177 | normalize_structure:21, safe_name:33, normalize_formula:41, is_missing_reference:57, resolve_reference_path:62, load_rows:68, write_rows:85, json_text:98, structure_fields:103；其余见JSON |
| [src/cryoxplorer/evaluation/__init__.py](../../../src/cryoxplorer/evaluation/__init__.py) | 18 | 入口/配置/导出 |
| [src/cryoxplorer/evaluation/matching.py](../../../src/cryoxplorer/evaluation/matching.py) | 467 | StructureMatchConfig:33, StructureMatch:55, load_structure:81, match_structures:105, _match_loaded_structures:120, match_ranked_structures:131, _evaluate_candidate:150, match_lowest_energy_structures:167, match_benchmark_csv:175；其余见JSON |
| [src/cryoxplorer/evaluation/matching_cli.py](../../../src/cryoxplorer/evaluation/matching_cli.py) | 92 | top_n:15, parse_args:27, main:55 |
| [src/cryoxplorer/evaluation/selection.py](../../../src/cryoxplorer/evaluation/selection.py) | 72 | RankedStructure:16, select_lowest_energy_structures:30, copy_selected_structures:47, enthalpy_per_atom_ev:25 |
| [src/cryoxplorer/evaluation/selection_cli.py](../../../src/cryoxplorer/evaluation/selection_cli.py) | 67 | parse_args:21, write_selection_csv:31, main:42 |
| [src/cryoxplorer/execution.py](../../../src/cryoxplorer/execution.py) | 176 | CpuSlot:14, LocalCpuSlots:28, execute_local:63, wrap_command:18, apply_environment:21, __init__:31, acquire:54, cancel:101, run:110；其余见JSON |
| [src/cryoxplorer/generation/__init__.py](../../../src/cryoxplorer/generation/__init__.py) | 5 | 入口/配置/导出 |
| [src/cryoxplorer/generation/airss.py](../../../src/cryoxplorer/generation/airss.py) | 10 | prepare_seed:6 |
| [src/cryoxplorer/generation/frozen.py](../../../src/cryoxplorer/generation/frozen.py) | 73 | read_prepared:12, freeze_candidates:52 |
| [src/cryoxplorer/generation/registry.py](../../../src/cryoxplorer/generation/registry.py) | 31 | _airss:4, _tcsp:10, prepare_generator:20, generator_assets:26 |
| [src/cryoxplorer/generation/tcsp/__init__.py](../../../src/cryoxplorer/generation/tcsp/__init__.py) | 6 | 入口/配置/导出 |
| [src/cryoxplorer/generation/tcsp/bertos.py](../../../src/cryoxplorer/generation/tcsp/bertos.py) | 54 | BertosPredictor:11, __init__:12, __call__:18 |
| [src/cryoxplorer/generation/tcsp/core.py](../../../src/cryoxplorer/generation/tcsp/core.py) | 242 | TCSPResources:27, generate_full_anonymized_formula:39, formula_euclidean_distance:47, pair_euclidean_distance:64, replacement_pairs:74, element_replace:93, validate_candidate:98, TCSPGenerator:107, __post_init__:34；其余见JSON |
| [src/cryoxplorer/generation/tcsp/export.py](../../../src/cryoxplorer/generation/tcsp/export.py) | 84 | export_candidates:12 |
| [src/cryoxplorer/generation/tcsp/preparation.py](../../../src/cryoxplorer/generation/tcsp/preparation.py) | 23 | resource_hashes:7, prepare:15 |
| [src/cryoxplorer/generation/worker.py](../../../src/cryoxplorer/generation/worker.py) | 42 | main:11 |
| [src/cryoxplorer/inputs.py](../../../src/cryoxplorer/inputs.py) | 30 | read_inputs:9 |
| [src/cryoxplorer/locking.py](../../../src/cryoxplorer/locking.py) | 40 | lock_is_held:11, file_lock:26 |
| [src/cryoxplorer/progress.py](../../../src/cryoxplorer/progress.py) | 248 | _prepares_candidates:30, progress_totals:35, ProgressDisplay:50, watch_status:227, __init__:53, __enter__:81, _detail:87, update:130, __exit__:222 |
| [src/cryoxplorer/records.py](../../../src/cryoxplorer/records.py) | 348 | now:19, canonical:23, digest:27, component:35, atomic_bytes:41, write_json:58, read_run:62, structure_limit:79, parse_res:84；其余见JSON |
| [src/cryoxplorer/relaxation/__init__.py](../../../src/cryoxplorer/relaxation/__init__.py) | 5 | 入口/配置/导出 |
| [src/cryoxplorer/relaxation/config.py](../../../src/cryoxplorer/relaxation/config.py) | 111 | RelaxationConfig:14, get_relaxation_config:108, __post_init__:27, uses_cuda:56, to_dict:59, local_model_path:62, command_options:75, environment:82 |
| [src/cryoxplorer/slurm/__init__.py](../../../src/cryoxplorer/slurm/__init__.py) | 1 | 入口/配置/导出 |
| [src/cryoxplorer/slurm/execution.py](../../../src/cryoxplorer/slurm/execution.py) | 130 | SlurmOptions:18, submit:42, __post_init__:33 |
| [src/cryoxplorer/slurm/scheduler.py](../../../src/cryoxplorer/slurm/scheduler.py) | 105 | SchedulerQuery:16, _format_array_indices:21, submit_job:36, query_jobs:45, _parse_state_lines:74, _run:88, _write_json:102 |
| [src/cryoxplorer/slurm/status.py](../../../src/cryoxplorer/slurm/status.py) | 55 | status:12 |
| [src/cryoxplorer/worker.py](../../../src/cryoxplorer/worker.py) | 36 | main:12 |
| [src/cryoxplorer/workflow.py](../../../src/cryoxplorer/workflow.py) | 552 | RunOptions:29, validate_run_paths:51, prepare_run:81, verify_assets:207, _map_outputs:225, _ingest:242, _add_counter:308, _prepare_batch:319, run_formula:347；其余见JSON |

## 附录 B：核查记录

- 本次工作树Git HEAD：`9bc17e8285cad44e90951e7b562ac83b0bbe42de`；已有修改清单保留于source-inventory.json。
- 报告共定位 138 处函数/类引用，去重后 65 个位置；逐个验证文件与行号。
- 源码/配置/脚本/测试在写报告前后SHA-256一致；只新增当前报告目录。
- 没有运行工作流、测试套件、模型/优化器、MP网络或Slurm命令；只执行标准库静态解析/哈希。
