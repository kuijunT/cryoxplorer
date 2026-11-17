# P0：现有功能测试基线与回归验证

执行时间：2026-11-16晚至2026-11-17凌晨（Asia/Shanghai）；目录日期按开始日命名。项目：`/home/taokuijun/cryoxplorer`。本阶段仅新增测试和交付目录，没有进行 P1/P2、业务修复或架构修改。

## 1. 基线对象与环境

- 当前 Git HEAD：`9bc17e8285cad44e90951e7b562ac83b0bbe42de`；存在既有未提交修改。测试针对工作树而非干净 HEAD，原状态与逐文件 SHA-256 保存在 [environment-and-worktree.json](environment-and-worktree.json)。
- 使用 `/home/taokuijun/.Structure-search/bin/python`；完整 Python、平台和已安装包版本见环境快照。显式设置 `PYTHONPATH=/home/taokuijun/cryoxplorer/src`，避免与归档副本混淆。
- `PYTHONDONTWRITEBYTECODE=1`，pytest cache、basetemp、输出 run、mock 模型、CELL、RES 和调度记录全部使用 `/tmp`。没有运行真实AP、MP联网、Slurm提交、GPU训练或DFT。
- 沿用现有 integration 的显式 opt-in 门槛，将三个 `CRYOX_RUN_*_INTEGRATION` 设为0。跳过的是需要真实权重/外部程序的原有测试，不是新增跳过规则；它们不能记为验证通过。
- 既有 fixtures：`tests/unit/conftest.py:fake_ap/make_run/result_store`；TCSP 原有 fixture 用临时模板和 stub 氧化态预测，实际执行 TCSP 逻辑/CELL 导出和准备子进程。真实 pymatgen/ASE/StructureMatcher 在CPU上处理小型合成结构，优化/调度边界使用fake/mock。

## 2. 完整执行记录

### 2.1 首次收集失败：保留原始失败

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/src" \
CRYOX_RUN_AP_INTEGRATION=0 CRYOX_RUN_TCSP_EXPORT_INTEGRATION=0 \
CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=0 \
/home/taokuijun/.Structure-search/bin/python -m pytest tests -q -ra \
  --junitxml=/tmp/cryox-p0-baseline.xml \
  -o cache_dir=/tmp/cryox-p0-cache --basetemp=/tmp/cryox-p0-baseline
```

**结果：收集阶段1个错误，未执行测试。** `tests/integration/test_tcsp_export.py` 与 `tests/unit/test_tcsp_export.py` 同名，默认 pytest import 模式产生 import-file mismatch。分类为**测试发现/组织问题**，不是业务算法断言失败，也不是外部模型缺失。证据：[initial-collection.log](initial-collection.log)、[initial-collection.xml](initial-collection.xml)。

没有删除pycache、重命名既有文件或修改pytest配置；后续命令使用官方pytest提供的 `--import-mode=importlib`，保留所有原用例。该参数只解决收集问题，不屏蔽测试断言。

### 2.2 原有用例基线

沿用上述环境，执行：

```bash
python -m pytest tests --import-mode=importlib \
  --ignore=tests/unit/test_p0_contracts.py -q -ra \
  --junitxml=/tmp/cryox-p0-original.xml \
  -o cache_dir=/tmp/cryox-p0-cache --basetemp=/tmp/cryox-p0-original
```

`--ignore` 仅将本次新建文件排除在“原有测试”统计之外，最终回归包含它，不是忽略失败测试。实际结果见第3节及原始XML。

### 2.3 新增测试专项

```bash
python -m pytest tests/unit/test_p0_contracts.py -q \
  --junitxml=/tmp/cryox-p0-added.xml \
  -o cache_dir=/tmp/cryox-p0-cache --basetemp=/tmp/cryox-p0-added
```

**13 passed，1.69秒。** 这是实际执行结果；使用了monkeypatch、临时文件、现有fixtures，并非真实势函数验证。证据：[added-tests.log](added-tests.log)、[added-tests.xml](added-tests.xml)。

### 2.4 最终全量回归及复现入口

```bash
P0_PYTHON=/home/taokuijun/.Structure-search/bin/python \
  reports/testing/p0-baseline-20261116/run_p0.sh
```

[run_p0.sh](run_p0.sh) 每次新建独立 `/tmp/cryox-p0-repeat.XXXXXX`，禁用真实integration opt-in，设置HF/Transformers离线，使用importlib导入模式运行**所有原有和新增用例**，保存日志及JUnit XML，失败时保留非零退出码。它不会自动删除旧证据、不下载依赖、不调用真实sbatch。实际当前目录通过脚本开头打印并核对。源码中外部API/mock边界仍是测试隔离基础，此脚本不是系统级网络防火墙。

还对原有取消失败用例单独复测，未改变其15秒等待、20秒communicate超时或任何断言。原始命令和结果保存于 `cancel-reproduction.*`。

## 3. 实际测试结果与问题分类

| 执行 | JUnit总数 | 通过 | 失败 | 收集错误 | 跳过 | JUnit耗时（秒） | 日志 / XML |
|---|---:|---:|---:|---:|---:|---:|---|
| 原始收集 | 1 | 0 | 0 | 1 | 0 | 13.413 | [initial-collection.log](initial-collection.log) / [XML](initial-collection.xml) |
| 原有用例/importlib | 407 | 402 | 1 | 0 | 4 | 344.810 | [original-suite.log](original-suite.log) / [XML](original-suite.xml) |
| 新增契约测试 | 13 | 13 | 0 | 0 | 0 | 1.692 | [added-tests.log](added-tests.log) / [XML](added-tests.xml) |
| 最终全集 | 420 | 415 | 1 | 0 | 4 | 330.525 | [final-suite.log](final-suite.log) / [XML](final-suite.xml) |
| 取消用例单独复测 | 1 | 1 | 0 | 0 | 0 | 2.969 | [cancel-reproduction.log](cancel-reproduction.log) / [XML](cancel-reproduction.xml) |
| 本地执行模块复测 | 4 | 4 | 0 | 0 | 0 | 10.662 | [execution-reproduction.log](execution-reproduction.log) / [XML](execution-reproduction.xml) |

收集错误行的1项是pytest合成的错误记录，不是执行过1个业务测试。原有全集407项=403个单元参数化用例+4个原生integration用例；最终420项=原有407+新增13，415通过、1失败、4跳过。单独复测与专项不能再次相加冒充独立测试总数。stdout耗时为原有344.84秒、最终330.55秒；表中JUnit时间包含其记录的完整session时间，二者可能略有差异。

**原有失败及分析：** `tests/unit/test_execution.py:38 test_local_executor_forwards_cancellation_and_reaps_ap_children` 在全集上下文中两次失败，断言位于第57行：SIGTERM后顶层命令退出码130断言已经通过，但cached_progress仍为RUNNING而非STOPPED。两个临时run的local-execution.json记录worker返回-9；这与executor取消后宽限超时强杀路径相符（`src/cryoxplorer/execution.py:128–134`），说明不能把顶层退出130当作公式状态已落盘的证据。

单用例复测和模块四用例复测均通过，故暂分类为**现有取消路径的套件上下文/时序敏感失败，根因未关闭**，不能断言只是测试问题或只是机器负载；也没有外部模型/服务缺失证据。未进行业务修复、延长等待、改断言、xfail或跳过。完整全集第一次在受限执行环境运行，最终全集及专项在获准的正常项目执行环境运行，故失败也不能仅归因于受限执行环境。

由于失败提前终止该用例后续断言，全集中的该用例并未完成其AP子进程已回收断言；专项通过验证了专项上下文的完整路径，不代表全集故障已修好。临时缓存、worker退出及相关文件快照见[cancellation-evidence.json](cancellation-evidence.json)。后续建议在复现整套收集/执行顺序下记录信号到达、AP退出、ingest/checkpoint进度及强杀时间，定位为何worker没能在宽限内完成；这是后续修复工作，未在P0改业务。

**警告：** 两次全集均有1条pymatgen警告，来自负向组成替换测试中模板不存在待替换物种；测试仍验证错误组成被拒绝，不将警告抹去或计为失败。

**外部资源：** 4项integration沿用原有opt-in规则而跳过，原因是本任务不授权原生推理/弛豫；没有将它们误记为资源已齐全或验证成功。


失败不会因补测试而被“修复”；本阶段不改业务代码、不放宽断言。若问题涉及现有取消/进程清理，须在单独修复任务中复现、定位和补回归，再重新评估P1门槛。测试收集模式修正与业务失败应分别记录。

## 4. 覆盖矩阵：已有覆盖优先复用

下列用例均纳入最终回归；通过状态以JUnit为准。可执行合同来自当前实现/测试，不把历史报告作为测试结果。完整函数/行号见 [source-and-test-inventory.json](source-and-test-inventory.json)。

| 范围 | 已有主要测试文件与行为 | 验证方式/边界 |
|---|---|---|
| AIRSS输入、seed、CLI与目录 | `test_generator_config.py`、`test_workflow_cli.py`、`test_output_layout.py`、`test_task_defaults.py` | 临时seed、fake AP；默认生成/显式backend、seed/YAML优先级、目录覆盖、多CSV独立、重复CSV拒绝、resume |
| AIRSS search与预算 | `test_workflow.py`、`test_ap_cache.py` | fake search产生CELL/RES；数量、时间、divergence、缺失结果、环境错误；不验证真实buildcell分布 |
| TCSP算法与错误案例 | `test_tcsp_generation.py`、`test_tcsp_comparison.py`、`test_tcsp_baseline_capture.py` | 临时/已有小型模板、GaCo/PaO物种映射、顺序/评分、错误组成与坏模板；非生产数据库推理 |
| TCSP导出 | `test_tcsp_export.py` | 合成晶格/位点/CELL往返、候选顺序与metadata开关、重复目录保护 |
| TCSP冻结/恢复 | `test_generator_workflow.py` | stub BERTOS、真实prepare子进程、fake AP；冻结一次、sidecar不依赖、hash变化拒绝、SIGTERM、池耗尽、保留已提交候选 |
| Records | `test_records.py`、`test_output_layout.py` | 真正临时文件事务；显式收敛标志、NaN/不完整RES、hash/路径/身份、intent崩溃恢复、重复提交不覆盖 |
| 公式恢复/锁 | `test_workflow.py`、`test_locking.py` | fake AP及操作系统锁/信号；缓存重建、锁互斥、未完成批次改relax重放、完成候选不重算 |
| 本地CPU/取消 | `test_execution.py`、`test_relaxation_resources.py` | taskset/真实子进程但计算为fake；CPU槽、线程、信号、回收；失败项不能记作通过 |
| Slurm | `test_slurm_workflow.py`、`test_slurm_scheduler.py`、TCSP shared-worker用例 | submit_job/query_jobs mock；本地bash执行生成脚本用fake AP；数组offset/dependency、UNKNOWN防重、显式重试计数，无真实Slurm |
| 后端/设备/环境 | `test_relaxation_config.py`、`test_ap_cache.py` | 命令环境与选择器mock、真实临时权限/rename探测；不证明GPU驱动/大模型可用 |
| Matching | `test_matching.py`、`test_matching_stages.py`、`test_matching_cli.py` | 真正StructureMatcher+合成晶体；generation/relax/both、收敛筛选、Top-N、unknown、重复参考与输出冲突、复制 |
| Selection | `test_selection.py`、`test_selection_cli.py` | 合成commits；只CONVERGED、每原子焓排名、缺额报错、复制防覆盖 |
| Benchmark/Dataset/MP | `test_benchmark.py`、`test_dataset_builder.py`、`test_dataset_cli.py`、`test_download_mp_references.py` | 合成结构+FakeMPRester；组成/参考、分级、CIF写、标准schema；不联网 |
| 历史数据工具/实验脚本 | `test_legacy_import.py`、`test_project_scripts.py` | 临时旧格式树、fake cryox；不操作历史run |
| 专项分析/报告 | `test_csp_analysis.py` | 小型临时结果与统计；不验证生产数据的科研结论 |
| 原生真实integration | `tests/integration/` 4个显式opt-in用例 | **未执行**：真实AP/模型、真实BERTOS/模板资源；外部验证门槛保留 |

## 5. 新增的13项回归断言

只新增 [test_p0_contracts.py](../../../tests/unit/test_p0_contracts.py)，没有修改原有测试或fixtures；主要补测试以前没有显式组合覆盖的边界，未重复编写已有完整冻结/取消流程。

| 测试函数（参数化后的数量） | 新覆盖的合同 | 对应业务源码 |
|---|---|---|
| `test_registry_dispatch_preserves_arguments_and_return_identity`（1） | registry只做调用分派，原formula/config/count透传，返回对象不改写；不执行新算法 | `generation/registry.py:prepare_generator` |
| `test_candidate_kind_currently_inherits_tcsp_topn_policy`（2） | 用仅存在于monkeypatch中的probe刻画当前所有candidates被注入topn默认10/显式3；原式保留；prepare不生成、不要求AP或模型 | `workflow.py:prepare_run` |
| `test_ingest_cross_composition_current_mode_boundary`（2） | 同一Ge候选放Si任务：纯生成提交GENERATED；弛豫分支INVALID且有错误组成原因；计数不算收敛 | `workflow.py:_ingest`、`records.py:commit_candidate` |
| `test_frozen_identity_does_not_geometrically_deduplicate`（1） | 两个不同候选路径即使字节相同也保留；已有冻结不调用AP准备；任一文件被改后拒绝读取 | `generation/frozen.py:freeze_candidates/read_prepared` |
| `test_terminal_json_failure_leaves_recoverable_or_rejected_intent`（3） | 在终态JSON写入前注入异常：产物与intent保留但计数仍0；相同请求可完成一次；改产物拒绝覆盖；改请求拒绝intent冲突 | `records.py:commit_candidate/progress` |
| `test_formula_summary_mixed_candidate_outcomes`（3） | 同组命中+异常仍success且保留error_count；不命中+异常为unknown；全部不命中为fail | `evaluation/matching.py:match_summary` |
| `test_direct_prepare_api_still_merges_csv_and_defaults_to_search`（1） | 直接API当前仍合并多CSV、去重formula且默认search，与CLI新默认不同；只准备不计算 | `workflow.py:prepare_run`、`inputs.py:read_inputs` |

**现状刻画不等于认可缺陷：** topn泛化耦合、纯生成跨组成校验缺口、直接API/CLI差异被显式冻结为P0观察值；若P1/P2计划有意改变，需同步明确新合同、替换对应characterization断言和保留AIRSS/TCSP既有科学结果。不得把所有P0断言永久视为不可变产品设计。

## 6. P1/P2兼容保护清单

| 合同 | 必须保持的正常行为 | 允许未来明确改变的边界/风险 |
|---|---|---|
| registry与Generator返回 | AIRSS返回seed；TCSP返回kind/cells/资源哈希与计数，延迟导入；内部metadata可省略 | 新算法协议可以扩展，但不得让旧分派静默改变 |
| AIRSS执行路径 | formula seed与原生候选名；AP search build-only和ML relax区分 | 不把AIRSS生成伪装成TCSP候选池 |
| TCSP候选路径 | 原模板检索/排序/映射、CELL往返、完整生成后数量截断、候选顺序和错误记录 | 此阶段不优化预测缓存/算法或重新排序 |
| prepare配置 | schema3 spec冻结、原始formula与目录formula关系、CSV/seed快照、输出路径与run_id | topn仅适用TCSP的改造需有明确测试迁移；无条件输入不是假formula |
| run_formula | 单formula writer，配置/资源变更拒绝，达到数量/耗尽/时间预算的既有原因码 | 新任务身份设计须隔离旧formula路径，不能无提示混组成 |
| freeze/replay | 成功冻结不重采样；准备中断可重做；提交后丢库拒绝；sidecar非必要 | 不承诺扩散timestep/优化器内部checkpoint；几何去重尚未实现 |
| Records | intent先于公开产物，终态JSON最后；hash/路径/ID校验，已有提交幂等；公开唯一generation输入 | 已存在产物不随意覆盖；不得以新架构关闭校验 |
| _ingest | 显式RES收敛判断、错误组成INVALID、缺失/坏结果分类，已提交候选跳过 | 纯生成输入组成校验可以作为P2显式新合同，但不能先改业务再重写测试掩盖 |
| 本地/Slurm | CPU槽不重叠、共享worker、取消回收、UNKNOWN防重、预算与重试计数 | 生成GPU与弛豫GPU当前不独立；新算法前需专门验证资源合同 |
| 评价 | 只读显式run/commits；relax只CONVERGED，generation输入；unknown与负例分离、stage分组 | 新的混合组成模式应另定义参考与排名语义；不能混排不同formula焓 |
| 恢复 | 恢复绝对路径与冻结模式；完成候选不重算；损坏拒绝而非自动再生成 | 不以恢复名义修改历史文件或重新计算科学身份 |

源码、测试函数起止行和SHA清单用于定位，避免仅凭这张表推测实现。复现时应先核对环境与工作树；HEAD相同但dirty内容不同，不构成同一测试对象。

## 7. 当前风险与外部环境限制

- 真实buildcell分布、真实TCSP/BERTOS推理、生产资源/数据库和原生势函数弛豫未验证；4个integration跳过不能补足这部分。
- fake AP测试真实信号/进程控制，但不代表所有外部后端及其孙进程都能同样退出；取消用例的实际失败仍是P0风险。
- 临时本地文件系统的原子写/锁不证明生产NFS上的锁、断电持久性或全部竞态；未做断电或真实调度集群实验。
- Slurm成功提交与写submission JSON之间的崩溃窗口、未授权外部writer、不同backend日志变化、GPU可见设备分配仍需专项测试；不得以mock全通过宣称集群保障。
- 同字节候选冻结不是几何去重；hash不证明物理有效性。固定formula合同尚不支持自由组成生成器。
- 当前没有覆盖全部资源/代码/驱动的完整环境锁，也不保证跨机器逐位复现。
- 原生模型/服务验证仍需单独授权、外部资源与小规模明确opt-in；本次不准备这些环境。

## 8. 是否具备进入P1的测试保障

**P0基线已建立，但尚不能宣布具备干净的P1回归门禁。** 新增13项全部通过，最终415项通过提供了广泛的fake/mock和结构数据处理保护；现有取消可靠性用例在两次全集中失败，必须保留为非零门禁。

建议先以独立缺陷任务定位并修复该上下文敏感失败，再在相同命令下得到无失败的全集结果，才进入会改动Workflow/执行/恢复合同的P1。若仅审阅P1方案，可以继续设计讨论，但本次不授权或提前开始改造。原生模型/真实Slurm/NFS验证是另一层外部验收，不能由此fake/mock门禁代替。

本阶段的价值是提供可重复执行的基线、保留真实失败、固定旧行为边界，而不是将任何一次绿色结果包装为所有生产功能已验证。业务缺陷如需修复，应在另一个明确授权阶段进行，不属于本次P0。

## 附录：本次新增测试源码位置

- [test_registry_dispatch_preserves_arguments_and_return_identity](../../../tests/unit/test_p0_contracts.py#L20)，第20–32行。
- [test_candidate_kind_currently_inherits_tcsp_topn_policy](../../../tests/unit/test_p0_contracts.py#L36)，第36–51行。
- [test_ingest_cross_composition_current_mode_boundary](../../../tests/unit/test_p0_contracts.py#L55)，第55–76行。
- [test_frozen_identity_does_not_geometrically_deduplicate](../../../tests/unit/test_p0_contracts.py#L79)，第79–102行。
- [test_terminal_json_failure_leaves_recoverable_or_rejected_intent](../../../tests/unit/test_p0_contracts.py#L106)，第106–140行。
- [test_formula_summary_mixed_candidate_outcomes](../../../tests/unit/test_p0_contracts.py#L145)，第145–154行。
- [test_direct_prepare_api_still_merges_csv_and_defaults_to_search](../../../tests/unit/test_p0_contracts.py#L157)，第157–168行。

业务源码契约定位：

- [generation/registry.py:20 prepare_generator](../../../src/cryoxplorer/generation/registry.py#L20)
- [workflow.py:81 prepare_run](../../../src/cryoxplorer/workflow.py#L81)
- [workflow.py:242 _ingest](../../../src/cryoxplorer/workflow.py#L242)
- [workflow.py:347 run_formula](../../../src/cryoxplorer/workflow.py#L347)
- [generation/frozen.py:12 read_prepared](../../../src/cryoxplorer/generation/frozen.py#L12)
- [generation/frozen.py:52 freeze_candidates](../../../src/cryoxplorer/generation/frozen.py#L52)
- [records.py:162 commit_candidate](../../../src/cryoxplorer/records.py#L162)
- [records.py:252 validate_commit](../../../src/cryoxplorer/records.py#L252)
- [records.py:299 progress](../../../src/cryoxplorer/records.py#L299)
- [execution.py:63 execute_local](../../../src/cryoxplorer/execution.py#L63)
- [slurm/execution.py:42 submit](../../../src/cryoxplorer/slurm/execution.py#L42)
- [evaluation/matching.py:328 match_summary](../../../src/cryoxplorer/evaluation/matching.py#L328)
