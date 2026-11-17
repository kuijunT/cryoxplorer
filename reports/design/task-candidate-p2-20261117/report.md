# CryoXplorer P2：任务身份与组成解耦实施报告

日期：2026-11-17；项目：`/home/taokuijun/cryoxplorer`。
起点 HEAD：`9bc17e8285cad44e90951e7b562ac83b0bbe42de`，包含 P0/P1 及用户已有未提交修改。
[阶段 A 方案](plan.md)先于业务改动保存；[初始状态/哈希/环境](initial.json)用于区分本次改动与既有工作树。
未迁移、修改或删除历史任务/结构/模型；未安装依赖、联网下载、提交 Slurm 或执行真实科学计算。

## 1. 实现结果与边界

新增明确的 `run --task-config FILE`，使用独立 task_id、Adapter 声明的模式与条件。
同一任务可以冻结、记录并可选弛豫不同实际组成的候选；新任务采用 schema-4，旧 formula/CSV 任务继续
使用 schema-3。执行循环、AP、冻结库和 Records 事务均复用，没有建立第二套 Workflow/状态机/提交系统。

当前正式 AIRSS/TCSP Adapter **仍只支持 formula 模式**，没有接入 MatterGen/Flow Matching 或新的物性模型。
chemical_system、unconditional、property 的 Core 路径通过仅用于测试的 Adapter 验证。
“条件生成请求”不等于已验证达到了某个电子/热力学性质；测试 property 是可从结构核实的 max_atoms，
没有进行带隙、形成能或 DFT 性质验证。

## 2. 改造前后架构

原实现中 formula 同时是组成约束、工作目录、锁名、数组索引、AP seed 名和评价分组。
其中真正需要固定化学式的是 AIRSS seed、TCSP 原算法与固定组成校验；执行器只需要稳定的任务 key。
AP Relax 使用 `--cell inputs/*.cell`，不需要统一 formula。

```mermaid
flowchart TD
    F[旧入口 formula / CSV] --> S[spec.formulas: 身份与化学条件合并]
    S --> EX[local / Slurm / formula worker]
    EX --> W[run_formula / 唯一执行循环]
    W --> G[P1 Registry: seed 或 candidates]
    G --> AP[AP Search 或冻结后 Relax]
    AP --> R[Records schema 3 / OUTPUT-FORMULA]
    R --> E[formula 参考匹配 / 排名]
```

```mermaid
flowchart TD
    OLD[旧 formula / CSV] --> P[共享 prepare_run]
    NEW[新 task-config: task_id + conditions] --> P
    P --> MAN[不可变 schema 3 或 schema 4 manifest]
    MAN --> EX[相同 local / Slurm executor / worker]
    EX --> LOOP[run_formula 或 run_task / 相同锁与循环]
    LOOP --> REG[同一个惰性 Generator Registry]
    REG --> A[AIRSS seed / AP Search]
    REG --> C[有限候选 / prepare_task 或旧 prepare]
    C --> FR[既有 preparation worker / frozen checkpoint]
    FR --> V[从实际 CELL 提取组成 / 校验条件]
    V --> AP[GENERATED 或现有 AP Relax]
    A --> I[统一输入与结果 ingestion]
    AP --> I
    I --> REC[一个 Records 事务 / 按 schema 定位路径与身份]
    REC --> EV[真实组成分组 / 适用参考 / 受限能量排名]
```

本地与 Slurm 仍按任务 key 调用同一个 worker；没有跨任务全局调度器、DAG 或新计算后端。

## 3. 数据与存储合同

完整英文接口与可运行 AIRSS 配置示例见 [Task contract](../../../docs/task-contract.md)。

| 字段 | 含义与来源 |
| --- | --- |
| run_id | 独立运行身份，沿用既有生成方式。 |
| task_id | 用户提供的稳定路径安全 ID，不通过 formula 推导；每个 run 内唯一。 |
| generator | 本 run 所选算法；在每个任务请求中明确保存。 |
| generation_mode / conditions | Adapter 声明支持后规范化；不允许将元素体系或无条件输入伪装为 formula。 |
| candidate_id / attempt | 文件 stem 为候选身份；attempt 继续作为内部顺序及终态 JSON 序号。 |
| composition / atom_count | 从真实 CELL 获取；弛豫后由 RES 验证，不信任生成器自报组成。 |
| input_composition / reduced_formula | 初态元素计数及约分组成标签；同组成不同 formula units 可以生成和分组。 |
| task_config_hash / generator_assets / preparation_hash | 绑定任务请求、已冻结资源及候选库内容身份。 |
| status / reason / input_error | 原终态集合及明确错误；非法输入保留 INVALID，不当作几何匹配失败。 |

| 项目 | 旧 formula 任务 | 新 task 任务 |
| --- | --- | --- |
| manifest | schema 3 / kind workflow | schema 4 / kind generation-tasks |
| spec 索引 | formulas、generation_formulas | tasks 映射，不包含虚构 formulas |
| 控制目录 | RUN/FORMULA | RUN/TASK_ID |
| 结构目录 | OUTPUT/FORMULA/{generation,relax/BACKEND/RUN_ID} | OUTPUT/tasks/TASK_ID/{generation,relax/BACKEND/RUN_ID} |
| prepared 身份 | formula | task_id，entries 另含实际 input_info/error |
| 终态 JSON | 原 schema-3 字段 | schema-4 的任务、资源及实际组成字段 |

task-config 每个 run 共用一个 Generator/resource configuration；各 task 可使用不同模式和条件。
算法运行参数可放入 task-config 的 generator_options，经 P1 loader/Adapter 校验；资源配置仍使用
原 YAML。线程、预算、backend/model 和 executor 参数仍在 CLI。task-config 与旧输入/Generator CLI
旗标互斥，避免输入条件被覆盖或忽略。默认目录锚定任务配置实际父目录；恢复只使用已冻结绝对路径。

所有 schema-3 已提交数据保持原样。没有强制转换或原位迁移，也不支持旧于既有 schema-3 范围的恢复。
同一个 output 根下的旧 Si 与新 task_id=Si 通过 OUTPUT/Si 和 OUTPUT/tasks/Si 区分，已有测试验证。

## 4. 具体模块与调用

| 文件/函数 | 主要修改 |
| --- | --- |
| tasks.py: execution_ids / identity_field / fixed_formula / load_task_config | 最小身份查询、条件输入及版本化 YAML；无执行/状态机。 |
| generation/registry.py: GeneratorSpec / normalize_conditions / prepare_task | 增加声明模式与可选回调，复用单一注册表；公式 Adapter 自动转发原 prepare。 |
| candidates.py: candidate_info / check_conditions / inspect_input | ASE 读取实际原子/晶格/坐标/PBC，固定约分组成及 Adapter 条件校验；错误稳定跨 staging/public 路径。 |
| workflow.py: prepare_run | 新入口共享原子 run 创建、资源与模型冻结；新旧 schema 分开保存，不补假 formula。 |
| workflow.py: run_task / _run_formula_locked / _prepare_batch / _ingest | 新 entry 进入同一锁和循环；有效 CELL 才进入有限候选 AP；统一生成/弛豫校验；恢复与预算复用。 |
| generation/worker.py / frozen.py | task_id checkpoint、实际输入信息、内容/资源校验及重复 ID 拒绝；既有 rename/checkpoint 协议不变。 |
| records.py: read_run / formula_paths / commit_candidate / validate_commit | 按显式 schema 解析身份和路径；共用发布事务，task intent 绑定 run/task/config；保留字段不能伪造实际组成。 |
| cli.py / worker.py / execution.py / progress.py | 新 task-config 入口、身份 key 查找与展示；不改变科学参数、CPU slots 或取消 deadline。 |
| slurm/execution.py / status.py | 任务 ID 查询代替假 formula；现有数组/资源/锁/重试规则不变，scheduler.py 未修改。 |
| evaluation/tasks.py / matching.py / matching_cli.py | 复用原 matcher；按实际组成适用参考、未知/无参考和 task 级汇总；旧 CSV 列不变。 |
| evaluation/selection.py / selection_cli.py / __init__.py | 新 task 选择入口；跨组成必须显式筛选组成，旧 formula 排名接口保留。 |
| tests/unit/conftest.py | 追加可复用 P2 fixture；临时子进程注册测试 Adapter，未对用户公开假算法。 |
| 新增 tests/unit/test_tasks、test_candidate_validation、test_task_workflow、test_task_recovery、test_task_evaluation、test_task_execution、test_task_boundaries | 覆盖任务模型、输入、流程、事务、评价与故障边界。 |
| test_generator_workflow.py | 追加 TCSP 新任务入口默认/显式 topn 与原池顺序/数量合同。 |
| test_p0_contracts.py | 将旧纯生成错误组成放行刻画改为两种模式均 INVALID；其余可靠性断言保留。 |
| README / usage / generator-contract / architecture-evolution / module-change-history / 新 task-contract | 入口、存储、兼容范围、架构与限制更新。 |

AP 实际命令仍是 AP Search 或 `ap run relax --cell inputs/*.cell`，没有通过 task_id 更改元素/优化器。
本机 AIRSSpy 静态核查：`cli/cmd_run.py:2389` 枚举输入，`2404` 逐文件准备，`2533` 后的 ASE 分支
逐结构执行；`jf/ml_runners.py:719` 的 TorchSim 批处理将各结构分别转成 Atoms。Core 只交付实际 CELL，
没有引入统一伪 formula。这个结论是源码核查，**不等于真实多组成模型或 GPU 弛豫通过**。

## 5. 校验、计数与停止语义

输入校验覆盖存在/可解析、元素和原子数、有限且非奇异的 3D 晶格、有限坐标和周期性。
生成器的组成声明不参与权威组成赋值。固定组成按 reduced composition 接受 formula-unit 倍数；
新任务弛豫结果应保持它自己初态的元素计数，防止错误结果串到其他组成候选。

有限候选在送 AP 前过滤无效输入，并最终保留 INVALID 记录。AIRSS Search 在 AP 内部生成/优化，
Core 无法在其内部插入校验；结果收集时同样执行输入校验。两条路径都不再把错误组成的纯生成输入
提交为 GENERATED。该有意修正针对新 ingestion，不改写已有 schema-3 GENERATED 记录，也不改变
有效旧任务的目录、命名、状态含义与提交形状。

新任务区分 requested_count、produced_count、valid_candidate_count、committed_count、converged_count；
generator_reported_count 明确为生成器报告的原生数量，不冒充 Core 独立测量。
有限池处理完成为 DONE（inputs_exhausted 或 count_reached），并不保证科学预测成功。
不足请求的池、部分/全部无效池均保留真实计数；全部无效也可能 DONE，但 valid_candidate_count=0。
空候选或准备异常为 FAILED；时间预算/取消沿用 STOPPED 原因。任务级和候选级评价另行分开统计。

## 6. 故障与恢复验证矩阵

| 场景 | 验证方式与预期 |
| --- | --- |
| intent 后、产物后、终态 JSON 前崩溃 | 在原 Records 函数注入异常；纯生成和 fake 弛豫各覆盖，恢复相同 intent，不覆盖已有工件。 |
| 已提交、进度更新前中断 | 保留首条终态 JSON 字节；重建计数，仅处理尚未提交输入。 |
| prepared 已完成、rename 前中断 | 恢复校验已完成 checkpoint，生成调用总次数仍为 1。 |
| frozen / committed CELL 损坏、记录身份修改 | 拒绝恢复，不重新生成来掩盖损坏。 |
| 资源改变 | 在重入前拒绝；已有提交不改写。 |
| progress JSON 损坏 | 从终态记录重建，已提交 JSON 字节不变。 |
| 重复提交、重复候选身份、锁竞争 | 相同合法提交幂等；状态/输入冲突拒绝；重复池 ID 和并行 writer 拒绝。 |
| SIGTERM 中断 | 真实 worker/准备子进程和 fake AP；保存已完成结果，恢复仅重放 pending，生成只执行一次。 |
| 预算上限、候选池不足/空、准备异常 | 虚拟时钟/小型 fake pool，检查具体 reason、数量和记录。 |
| 多组成/单位胞倍数 | Li2O、LiO 和真实 Li4O2 超胞；实际元素计数正确，参考匹配只在适用组成内执行。 |
| 空结构、NaN/Inf、奇异晶格、PBC、坏 CELL | 解析器隔离测试及真实损坏 CELL；无有效输入不得送 AP。 |
| 没有参考/错误参考、多个任务同候选 ID | is_match=None 与 no_reference/reference_error；统计按 task/stage 去重，不能计成几何失败。 |
| 跨组成能量排名 | 未指定组成直接拒绝；同约分组成的合法 formula-unit 倍数可以比较每原子能量。 |
| local / Slurm / CLI | 真实本地假 worker；Slurm dry-run 和原 fake scheduler 回归，不提交真实作业。 |
| 新旧 schema 同时存在 | 同一 output 根的两种命名空间均能运行、读取、恢复；没有数据迁移。 |

## 7. 执行命令与实际结果

环境：Python 3.12.9，既有 `.Structure-search`；依赖版本见 initial.json。
所有 pytest 使用临时目录、源码 PYTHONPATH、禁写 pyc 和 importlib 模式。4 个真实集成 opt-in 保持关闭。

| 执行阶段 | 实际结果 |
| --- | --- |
| P2 改动前合同基线 | 35 passed，8.43 s。 |
| 阶段 B 任务/Registry | 29 passed，1.64 s。 |
| 输入校验旧合同迁移后 | 17 passed，7.55 s；原纯生成放行断言曾按预期失败，现改为更严格统一合同。 |
| 任务/进度/取消阶段 C | 51 passed，21.51 s。 |
| 旧 Matching/Selection 初步回归 | 16 passed，1.76 s。 |
| P2 完整专项 | 56 passed，80.83 s。 |
| 任务选项与 TCSP 默认/显式覆盖 | 15 passed，6.34 s。 |
| 第一轮 P0/P1/P2 全量 | 501 passed、3 failed、4 skipped，508 项，425.73 s。 |
| 修复后 Matching 专项 | 46 passed，15.86 s。 |
| 最终完整回归 | **504 passed、4 skipped、0 failed，508 项，434.43 s**。 |
| 关键 Records/恢复额外复测 | **34 passed，55.46 s**，含原 Records、任务故障与 SIGTERM、取消 deadline。 |

专项有重叠，不应相加。第一轮全量发现的是实际兼容回归：空 task_id 参数改变旧 mock/调用签名，
路由多读取一次 manifest，损坏 manifest 的 AttributeError 没有沿用旧报告捕获。已在实现中修复，
三个旧测试与其断言完全未改，46 项相关复测全部通过。

开发过程还曾发现新增 fixture 移动后缺少 workflow 导入，以及“同约分组成即同几何结构”的错误测试
构造。修复 fixture 导入，并通过整数最大公因数构造真实超胞；没有放宽 matcher 或跳过失败用例。
这些中间结果与最终日志已保存至 [logs](logs/)，没有覆盖 P0/P1 原有证据。
按模块的最终实际统计见 [coverage-results.csv](coverage-results.csv)，源码行号见 [source-locations.json](source-locations.json)。

复现完整回归：

```bash
P0_PYTHON=/path/to/existing/python \
  bash reports/testing/p0-baseline-20261116/run_p0.sh
```

关键恢复复测：

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m pytest \
  tests/unit/test_task_recovery.py tests/unit/test_task_execution.py \
  tests/unit/test_cancellation_deadline.py --import-mode=importlib -q \
  --basetemp=/tmp/cryox-p2-recovery-repeat -o cache_dir=/tmp/cryox-p2-cache
```

P1 历史基线为 449 项（445 passed、4 skipped），本次新增 59 项，预期总数 508；
这是与已有 P1 全量报告比较，并非声称本次改动前重新跑过全部 449 项。

## 8. 额外开销与范围验证

没有科学计算性能基准，不能把新增测试后的全集耗时差当作真实搜索速度变化。
静态开销可明确为：

- 每次候选输入检查读取/解析一个 CELL，O(原子数 + 文件大小)。准备冻结、批次前检查、ingestion、
  schema-4 commit 与恢复校验会分别执行必要验证；没有模型/性质预测或几何去重计算。
- 恢复时沿用所有已提交工件哈希与冻结库验证，schema-4 增加实际组成核对，O(总工件字节数 + 总原子数)。
- 每个新 run 额外保存一份 task YAML 快照；每个 prepared entry 增加组成/校验描述；每个终态增加任务
  和资源身份。完整 generator_assets 在记录中重复保存，元数据体积为 O(候选数 × 资源数)，未进行压缩/索引优化。
- 原子写入/intent、public summary、packed.res 和缓存仍走原机制；没有新的每候选进程、数据库或网络调用。
- 准备计数一次读取 frozen manifest 后复用，不在每次进度保存时重复解析整份候选清单。
- 新 key 查询为 O(任务数) 生成索引列表；不会改变 CPU 配额、Slurm 并发或 AP timeout 数学含义。

[改动范围验证](preservation.json)记录相对起点的文件哈希、21 个保护检查及新文件清单。
AP、锁、共享导出、AIRSS/TCSP 科学模块、relaxation、Slurm scheduler 及 P0 取消测试保持不变；
execution 中的 cancel 函数及 CPU slot 分配 AST 与起点一致。现有工作树修改保留。

## 9. 限制与后续模型接入前置条件

1. 尚未运行真实 AIRSS/TCSP 推理、ML 势、多组成 GPU 或生产 Slurm/NFS 验证；4 项跳过不算通过。
2. 新输入按 run 选一个 Generator，所有任务共用算法资源和预算设置；没有异构 Generator 的跨任务编排。
3. MatterGen/Flow Matching 仍需单独确认模型权重、支持条件、Python/torch/CUDA 环境、许可证和 Adapter。
4. 新模型须声明真实支持模式，完整传递条件、返回稳定有序 CELL、声明资源、校验可核实的结构约束。
   条件目标（如带隙）不保证生成结果已达到该性质；需要独立、科学适用的后验评价。
5. 不提供跨组成原始能量/每原子能量的稳定性排名，不新增凸包、形成能、DFT、训练或自动闭环。
6. 无完整 prepared checkpoint 的准备中断可能重试生成；“不重新生成”保证适用于已经成功冻结/有完整
   checkpoint 的候选。未提交计算在 SIGTERM 时没有完整结果则按既有协议重放，不承诺零重复计算。
7. 校验读取新任务时需要注册相应 Adapter 的轻量条件检查；这些回调不应加载推理模型或联网。

## 10. 最终验收结论

**P2 验收门槛通过：508 项，504 passed、4 skipped、0 failed；额外恢复专项 34 passed。**
对比 P1 的 449 项增加 59 项；没有新增 skip/xfail，4 项原有真实集成继续显式跳过。
两个 warning 分别来自测试 CIF 的浮点坐标理想化和原有错误物种替换回归，均非新失败。

测试 Generator 已实际通过 Li-O、多组成、无条件、属性请求、原子计数、冻结、可选假弛豫、
事务/中断恢复与按实际组成匹配/筛选。旧 AIRSS/TCSP 正常工作流及 P0 取消修复通过完整回归。
这些是 Fake/Mock 和小型实际结构 I/O 验证，不是预训练模型或真实优化精度验收。

- [最终全量日志](logs/full2-pytest.log) / [JUnit](logs/full2-results.xml)
- [额外 Records/恢复日志](logs/recovery-repeat.log) / [JUnit](logs/recovery-repeat.xml)
- [首轮兼容回归失败与证据](logs/full1-pytest.log) / [修复后专项](logs/match-compat.log)
- [只读核查的本机 AIRSSpy 版本与源码哈希](reviewed-runtime.json)

没有修改科学算法、AP/优化参数、取消 deadline 或历史实验数据；本次只完成 Core 通用化，
真实 MatterGen/Flow Matching 接入仍需按上述前置条件单独实施。

