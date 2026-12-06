# Module Change History（模块变更记录）

本文件按模块记录对后续开发有影响的变更。日期以现有运行记录和 changelog 为准；更细的用户可见条目仍见 `CHANGELOG.md`。

## 2026-11-23 · 交互式结构搜索教程

新增 [Notebook](../../tests/structure_search_walkthrough.ipynb)，并在双语教程与生成示例中加入入口。教程复用现有 CLI、配置及记录读取接口。见[分后端验收记录](../testing/structure-search-walkthrough.md)。

## 2026-11-19: P4-C2/C3 MatterGen and CrystalFlow

- Added Core model/condition Adapters, shared local resource checks, and the independent `external/generators` package.
  MatterGen supports unconditional/chemical_system; CrystalFlow supports full-count formula CSP/unconditional DNG.
  Inputs declare source_root, model_dir, environment_file, seed, batch size and existing runtime settings.
- Registry adds default-False requires_external_python. Runtime preflight enforces it and declared formula support;
  replay short-circuits and existing optional external Adapters remain valid. No IPC/schema/output format change.
- External inference returns ordinary CELL candidates to the unchanged supervisor/finalizer/freeze/Records path.
  Full-cell counts, immutable assets, indexed endpoint failures and finite batches are preserved; no automatic refill.
- Official native GPU and actual CLI/resume tests precede registration. Evidence and mock-versus-real validation are
  in `reports/implementation/p4-deep-generators-20261119/report.md`; upstream algorithms were not copied or patched.

## 2026-11-19: P4-C1 optional PyXtal Generator

- Added `generation/pyxtal.py`, a lazy Registry entry, the `pyxtal==1.1.5` optional extra, example YAML and tests.
  Only PyXtal gains the required space-group/seed settings, formula-unit multiplication and default sample count 1.
- Full original formula counts are passed to the upstream API. Fixed symmetry tolerances, version and resource
  hashes are saved; rejected samples are indexed, a short nonempty pool is allowed, and an empty pool fails.
- AIRSS/TCSP protocols, CLI defaults, schemas, output layout, execution kernel, publication and recovery are unchanged.
  No external runtime Core change is included before MatterGen/CrystalFlow's real-generation gates pass.
- Real CPU generation, CLI/resume and native AP/Symmetrix relaxation evidence and regression results are recorded in
  `reports/implementation/p4-20261119/report.md`; unsupported deep-model modes are not advertised as working.

## 2026-11-17: P3 Generator resources and opt-in external Python

- New `generation/runtime.py` normalizes one optional resource/runtime YAML block, stage environment and resource
  requirements. Existing config loader/registry route it separately from scientific options; default snapshots stay unchanged.
- New `generation/bridge.py` is standalone stdlib code for declared external finite Adapters; Core need not be installed
  there. Existing worker finalization/freeze is reused, with a supervised Core validation child after external sampling.
- `ap.py` handles generation-specific environment/timeout and external process-group/subreaper cleanup; startup,
  dependency and abnormal exit diagnostics stay in generation.log. The P0 outer 15s deadline remains unchanged.
- Local/Slurm check the maximum stage thread budget and either-stage CUDA requirements. AIRSS/TCSP remain CPU-only
  for generation; coupled AIRSS Search rejects independent runtime overrides, without changing its scientific path.
- No schema/data migration, dependency installation or old run rewrites. New runtime fields apply only when configured;
  explicit interpreter/bridge identities are frozen and checked on resume. Per-file line counts and full tests are in
  `reports/design/generator-runtime-p3-20261117/report.md`.

## 2026-11-17: P2 independent generation tasks and composition-aware candidates

- New `tasks.py` and `run --task-config`: explicit version-1 YAML, task IDs, declared modes/conditions and
  Generator-owned options. P1 Registry gains optional condition/prepare callbacks; AIRSS/TCSP remain formula-only.
- `workflow.py` shares preparation/loop/budgets/recovery via `run_task`; `candidates.py` validates actual periodic
  inputs in both generation and relaxation. Invalid finite inputs are recorded without sending them to AP.
- `records.py` keeps schema-3 records and adds schema-4 identity/actual composition, `OUTPUT/tasks/TASK_ID`,
  stronger task-bound intents and artifact/metadata verification using the same commit code. No historical rewrites.
- Worker, execution, progress and Slurm read explicit task identities; CPU slots and cancellation deadline are unchanged.
- Matching groups applicable references by actual composition and emits unknown/no_reference and task summaries.
  Selection rejects mixed-composition energy ranking without a composition filter. Legacy CSV fields stay unchanged.
- Intentional correction: wrong-composition/malformed generate-only inputs become INVALID, with the P0
  characterization replaced by equally strict assertions for both modes; valid historical commits remain readable.
- Added mixed-composition fake tests, record fault injection, cancellation/recovery and evaluation/CLI contracts.
  Evidence and compatibility limits: `reports/design/task-candidate-p2-20261117/report.md`.

## 2026-11-17: P1 fixed-formula Generator decoupling

- `generation/registry.py`: one static `GeneratorSpec` mapping replaces callable/kind parallel mappings;
  lazy lookup, basic return-contract validation and shared resource hashing route to Adapter functions.
- `config/generators.py`, `generation/airss.py`, `generation/tcsp/{config,preparation}.py`: YAML loading stays
  generic; algorithm fields, paths, defaults and resource declarations move to the selected Adapter.
  `tcsp_resource_paths` and `resource_hashes` retain forwarding entries.
- `workflow.py` forwards explicit `topn` without candidates-wide injection; TCSP retains effective default 10.
  `cli.py` reads protocol from the registry. Existing CLI flags, run snapshots, result schema and loops stay intact.
- `generation/export.py` mechanically receives CELL conversion; `tcsp/export.py` preserves the public alias.
  `progress.py` uses the selected name for candidate preparation, preserving AIRSS/TCSP text.
- Compatibility: direct configuration loading now includes normalized TCSP `topn`; frozen run effective values
  remain unchanged. Internal registry consumers must use `GeneratorSpec` instead of raw callable assignment.
  Existing current-schema frozen runs still use saved configuration. No historical migration or P2 model added.
- Added protocol/resource/lazy-import, pre-P1 byte fixture and test-only Adapter recovery tests. The intentional
  P0 candidates-to-topn characterization is replaced by rejection/non-injection assertions, not removed.
  Details and final test counts: `reports/design/generator-decoupling-p1-20261117/report.md`.

## 2026-11-17：修正本地取消宽限期竞态

- `execution.py:execute_local`：首次取消固定monotonic截止时间，wait使用剩余宽限，达到截止点才SIGKILL；
  修复取消前已启动wait(1)超时后立即强杀worker的问题，15秒数值、正常执行和AP参数不变。
- 新增 `test_cancellation_deadline.py` 的虚拟时钟/真实fake AP升级回归；`test_execution.py` 保留原关键
  断言并补充取消后候选JSON不变、恢复只重放未完成输入。没有修改AIRSS/TCSP/Workflow/Records。
- 兼容影响：只纠正本地取消等待，CLI、schema、结构布局、候选身份与科学结果不变；
  详细前后验证、P0历史失败及残余风险见 `reports/fixes/cancellation-deadline-20261117/report.md`。

## 2026-11-11: Explicit relaxation and independent task directories

- `cli.py`: omitted backend means generation only; explicit backend enables relaxation and is required for replay.
  Reject backend/generate-only conflicts and relaxation-only options without a backend. Resume uses saved configuration.
- Repeated CSVs now create independent runs after read-only input/path preflight; local execution is sequential,
  Slurm submission remains per run, and workers apply per run. Duplicate resolved CSV inputs are rejected.
- `workflow.py`: shared path checks and one manifest ID for default `ROOT/outputs/ID` and `ROOT/runs/ID`.
  CSV actual parent wins, otherwise explicit AIRSS seed parent (except replay), otherwise launch cwd.
  Single-run explicit paths remain exact; multi-CSV explicit paths are containers. No worker root inference added.
- Updated README, installation/usage guides, CLI/output-layout tests and new task-default tests.
  Existing runs, structures and reports are untouched. Commands relying on implicit relaxation must add a backend;
  callers relying on omitted preparation paths receive the new default layout. Direct API mode selection is unchanged.
- Verification: 42 baseline tests and 403 full regression tests passed; evidence and commands are recorded in
  `reports/fixes/task-root-defaults-20261111/verification.md`.

## 2026-11-08：按 AIRSS / TCSP 实际阶段展示进度

- `progress.py` 复用 Rich 组件：AIRSS 已完成尝试/生成成功/失败分开统计；TCSP 准备使用 Spinner，
  冻结后使用实际候选数，Replay 使用冻结库大小；准备期间隐藏未知分母、百分比、速度及 ETA。
  公式条统计所有终态，摘要区分正常结束、运行、等待、失败、停止和未知；阶段变化即时输出普通摘要。
- `workflow.py` / `records.py:checkpoint` 增加可选 activity 及仅写缓存的更新方式，仅供 UI；
  活动不进入候选结果、summary、配置哈希或恢复决策。旧缓存没有活动字段仍可显示计数与真实状态。
- `execution.py` 保留缓存 STOPPED 终态；`slurm/status.py` 增加可选 display_status 终态提示，
  `cli.py` 和进度组件用它展示。JSON 原 status、Slurm 防重提交和退出判断保留，CLI 参数不变。
- 更新 progress/execution/generator_workflow 测试及使用说明；相关回归 **161 passed**。
  Mock 验证准备、冻结恢复、批次、失败/超时、多公式、Slurm、watch、无进度与普通终端输出，
  不启动真实 BERTOS 或 AP。科学源码、结果收集/校验/提交函数和已安装依赖不变。
  证据：`reports/modulu_spilit/progress-display-20261108/`。

## 2026-11-08：TCSP 候选文件名与 AIRSS 风格统一

- `generation/tcsp/export.py` 改用 `formula-YYMMDD-HHMMSS-order-uuid6.cell`；化学式复用现有规范化，
  时间戳整批共用，序号至少四位并随批量扩展，保留同一 formula 候选的字典序。可选 JSON 文件名及
  `cell_file` 引用同步更新；CELL 序列化、生成算法、候选顺序和科学 metadata 不变。
- 新名称由已有冻结清单、AP 输入/输出、JSON 记录及 CSV 传递；不修改 Workflow/AP/Records 的命名处理。
  历史 `candidate_0001.cell` 仍可读取和恢复，不改写已有结构、清单或记录；独占目录和拒绝覆盖机制保留。
  CLI、配置、AIRSS 与其他生成路径沿用原行为，新导出名称为本次有意的输出格式变化。
- 更新 `test_tcsp_export.py`、`test_generator_workflow.py` 及 TCSP 集成测试，覆盖排序/唯一性、1 万候选序号、
  字节一致、生成/弛豫/CSV 衔接、发布中断和旧命名恢复。验证命令和结果见
  `reports/fixes/tcsp-naming-20261108/README.md`。
- 验证：全量单元 337 passed，真实基准导出/ASE 弛豫 2 passed，真实 TCSP 推理接 Mock AP 1 passed；
  生产 TCSP 目录 737 个文件的路径和哈希不变。额外的 TCSP/AIRSS 原生 Symmetrix 检查均在首次 FIRE 前超时，
  未验证通过，限制和原始记录保留在报告中。

## 2026-11-08：TCSP 结构级元素替换与候选错误记录

- `generation/tcsp/core.py` 将内部 `element_replace` 改为 Structure → Structure：复制模板并一次调用
  pymatgen `replace_species`，保持原始位点顺序、晶格、坐标、周期边界和属性；不再修改 CIF 文本。
- 保留模板检索、排名、氧化态预测/分组、映射排列与评分、topn 首行跳过及自匹配跳过顺序。
  坏模板或坏映射记录目标 formula、模板 ID/路径、映射、异常类型与原因，继续后续候选；结果新增 `candidate_errors`。
  所有选中模板都没有有效候选时明确抛出 ValueError，不再返回空列表；不从 topn 之外补选模板。
- `tcsp/preparation.py` 传递错误详情；`generation/worker.py` 在存在错误时将其写入 `prepared.json`，
  纳入原准备哈希。可选 metadata 关闭时仍可追溯；旧冻结记录继续可读，成功准备的恢复不重新生成。
- 新增两个实际 MP CIF 的只读测试副本，以及物种/位点/几何/CIF 往返、坏模板隔离、纯生成提交和恢复测试。
  不修改 BERTOS、评分、CLI、AIRSS、生产结构或已有运行。正常模板的候选顺序/评分不变；此前被错误替换阻断的
  formula 现在可产生有效候选，单个坏候选不再导致整个 formula 中止。
- 验证结果及复现命令见 `reports/fixes/tcsp-species-replacement-20261108/README.md`。


## 2026-11-07：AIRSS/TCSP 原生数量与公共执行参数适配

- CLI 保留 num-structures/chunk-size；AIRSS 未指定数量时尝试 1 次，TCSP 未指定时保留全部候选，
  显式数量在原生生成后按顺序截取并只导出/冻结保留项。新增 topn（默认 10，仅 TCSP），从 YAML 移除。
- time-budget-seconds 改名 max_running_time，仍为每个 formula 的总秒数预算。candidate-timeout 行为保留。
- RunOptions/spec 改用 num_structures/max_running_time，不恢复已删除的三个 CLI 参数；
  旧 schema-2 字段和成功目标仅用于历史冻结运行的只读恢复。
- AIRSS YAML 保存 seed_cell，显式 CLI 可覆盖；TCSP YAML 保存各资源路径，统一按 resource_root 解析校验。
- TCSP 准备适配/worker、Workflow、进度、Slurm 同步实际保留数量，修复有限候选耗尽后重复提交判断。
  纯生成 TCSP 不要求 AP；纯生成跳过弛豫模型/缓存，CPU 槽位与进程清理保持原机制。
- 主要文件：cli.py、workflow.py、config/*、generation/{registry,worker,tcsp/preparation}.py、
  records.py 的数量读取辅助函数、progress.py、slurm/execution.py、ap.py、execution.py，以及受影响测试/文档。
  不更改 AIRSS seed 构造、TCSP core/BERTOS/export 或 records 校验与提交算法；不安装/升级依赖。
- 验证：最终回归 205 passed；真实 TCSP/原始 8 候选 + Mock AP CLI 集成 1 passed。
  科学源码、结果收集函数、包版本及原始基准哈希保持不变，详见总报告第 16 节。


## 2026-11-07：移除成功目标和次数上限 CLI，数量默认 1

- CLI 移除 --target-successes 与 --max-attempts；--num-structures 默认 1，chunk-size 保持不变。
- 删除新任务隐式 500/10000 策略；RunOptions 默认 None/1，与 CLI 一致。
- 内部冻结字段 max_attempts/target_successes 和历史运行恢复规则保留，避免改写既有数据。
- 更新 run_local.sh、README、架构和集成报告；校验默认生成/弛豫一次、非收敛不补算、
  TCSP 自动 YAML 配置默认消费一次、旧选项拒绝与恢复不重算。
- 验证：73 项 CLI/Workflow/布局/Slurm/执行/进度回归及 1 项 TCSP CLI Mock 检查通过，
  脚本语法与差异检查通过；原有历史成功目标恢复测试继续有效。


## 2026-11-07：固定数量选项更名为 --num-structures

- cli.py 将 --stop-after-attempts 改为 --num-structures；旧拼写不再接受，--chunk-size 保持不变。
- 数量继续映射到内部 max_attempts，显式指定时不启用默认 500 个成功目标；
  失败计数、TCSP 有限候选耗尽、AP 调用、运行 schema 与 resume 行为不变。
- 更新现有 L5/L8 执行脚本、README、集成报告示例和相关测试；保留历史运行/日志原样。
- 新增数量与分批独立、完成后恢复不重算、参数帮助/互斥/非法数量的 CLI 验证。
- 验证：CLI/输出布局/Slurm 回归 35 项、TCSP 自动配置 CLI Mock 检查 1 项通过；
  两个更新脚本 bash -n 与 git diff --check 通过。未运行真实生成或弛豫。


## 2026-11-07：Generator 参数配置改用 YAML

- config/{airss,tcsp}.json 转为同目录 .yaml，配置值保持不变；generators.py 使用 PyYAML safe_load。
- 自动同名加载、自定义 --generator-config、相对资源路径、缺失配置及参数验证语义保留；
  支持 YAML 注释/空配置，拒绝非 mapping、非字符串键、无效语法及不安全的 Python 标签。
- CLI 帮助、包数据、配置说明和测试同步改用 .yaml；依赖声明增加 PyYAML>=6.0，
  直接使用 .Structure-search 已安装的 6.0.3，没有安装或升级软件包。
- 运行快照、终态记录、可选 metadata 的 JSON 格式及 resume 不重新读配置的行为不变。
- 验证：82 项配置/生成/Workflow/CLI/Slurm Mock 回归通过；离线 wheel 与项目外默认加载通过，
  依赖包版本未改变。完整记录见集成报告第 15.9 节。


## 2026-11-07：Generator JSON 合并到配置包

- 将根 configs/{airss,tcsp}.json 与说明移至 src/cryoxplorer/config/，移除空的根目录。
- config/generators.py 默认读取模块同目录；CLI 帮助、架构与集成报告同步更新。
- pyproject.toml 声明 cryoxplorer.config 的 JSON 包数据，安装后默认配置同样可用。
- 配置值、自定义 --generator-config、相对资源路径与既有冻结 run/resume 的行为不变。
- 验证：24 项配置/CLI 测试通过；临时副本离线构建 wheel，确认 JSON 入包及项目外默认读取成功，未安装依赖。


## 2026-11-06：阶段 4 Generator 配置、注册与正式 Workflow 集成

- 新增 config/generators.py、configs/{airss,tcsp}.json 及配置说明。新增 --generator（默认 airss）和
  --generator-config，默认按名称读项目 JSON；拒绝 JSON 覆盖公共参数。有效配置及资源哈希冻结在 run.json。
- registry 的 prepare_generator 返回 kind=seed / candidates 字典；新增 tcsp/preparation.py 复用原核心/导出。
  AIRSS seed 函数本身不变。inputs 仅在直接候选生成时保存原式，TCSP 检索不使用规范化目录名。
- generation/{worker,frozen}.py 只负责一次有界准备和原子 CELL 快照；ap.py 复用已有进程组监控管理准备 child，
  不改变 AP search/relax 命令及弛豫实现。workflow.py 复用原 replay 切片、停止、恢复和 GENERATED 提交。
- 新增运行 spec 字段 generator_config、generation_kind、generation_formulas、generator_assets；
  直接候选的 batch/record 增加 preparation_hash。没有强制候选 library.json、metadata 透传或新的 records schema。
- 成功快照恢复不再生成；失败/中断准备可重试；CELL/资源/快照校验失败明确停止，既有提交丢失快照拒绝重生成。
  finite generate-only 不执行 AP；可选 JSON 不参与执行及恢复。外部 replay 不加载 Generator 配置。
- 新增配置与自动生成/Mock AP 测试、显式 opt-in 的真实 TCSP CLI 基准集成；验证记录及精确统计见
  reports/modulu_spilit/tcsp-integration-analysis.md 第 15 节与 stage4/ 日志：最终回归 177 passed，
  真实 TCSP 两种配置各 8 候选 + Mock AP CLI 集成 1 passed，完整科学对照通过。
- 兼容影响：原 CLI 选项、AIRSS 默认、seed、文件名、输出布局、原 replay、本地/Slurm worker 不变；
  prepare_generator 的内部返回值由 seed Path 改为上述字典，Workflow 两处调用同步调整。
  TCSP core/BERTOS/export、依赖和原始基准不变；未增加 MatterGen/CrystalFlow 或新的执行框架。

## 2026-11-05：TCSP 3.3 简化 CELL 导出与原 replay 桥接

- 新增 `generation/tcsp/export.py:export_candidates`，并在包入口导出；默认仅写有序 candidate_0001.cell 等，
  save_metadata=True 仅增加同名 JSON。ASE 离线、分数坐标、16 位写入及 1e-8 写后往返校验，拒绝覆盖旧目录。
- 不创建 library.json，不增加候选管理/状态体系，Workflow 不读 JSON；core/BERTOS/依赖及
  workflow/records/registry/AP/CLI/AIRSS 无改动。报告第 13 节撤回先前的强制清单与 metadata 透传建议。
- 新增 `test_tcsp_export.py`，现有 Mock AP 可显式启用 CELL 实读；新增显式 opt-in 的 3.1 基准集成测试。
  受影响回归 97 项、额外真实基准导出集成 1 项通过。真实 TCSP 8 候选两种模式 CELL 字节一致，
  与基准晶格/周期坐标差最大约 4.82e-17 Å / 2.22e-16；两套原 replay Mock 批次均为 [3,3,2]。
- 真实 AP/ASE/MACE 1 候选/2 步产出有效 NONCONVERGED RES；Symmetrix 尝试 60 秒超时并记 INVALID，
  不把固定尝试 DONE 或 Mock 收敛标志当作真实收敛。完整证据在 `reports/modulu_spilit/stage3.3/`。
- 兼容影响：只新增独立导出 API/可选 JSON，无新 Generator 注册或 CLI 算法选择，尚未实施阶段 4。

## 2026-11-05：TCSP 分析报告合并为单一入口

- 合并两份报告，保留 `reports/modulu_spilit/tcsp-integration-analysis.md`；删除 docs 下重复副本。
  保留历史分析、3.1、3.2 和升级记录，补齐 Python 调用示例、验证边界及历史测试诊断。
- 架构/模块文档及升级简报引用统一指向保留报告；简报 README 的校验项同步更新。
- 仅调整文档和文档校验项，源码、环境、候选/预测、模型、基准及其校验值不变。

## 2026-11-05：TCSP Transformers 4.57.6 → 5.22.1，项目环境完整验证

- `tcsp/bertos.py` 改用 v5 正式 BertTokenizer 及保留行尾空格的 vocab 字典，维持原词表 token/ID；
  增加词表/检查点大小校验。模型加载仍延迟、仅本地，不变更编码序列、输出规则或权重。
- `pyproject.toml` 锁定 Transformers 5.22.1、tokenizers 0.23.1、safetensors 0.8.0、Hub 1.31.0、
  Click 8.4.2；regex/hf-xet 改由上游约束管理。现有 torch/NumPy/pymatgen 等版本不变，
  仅共享 Click 因 Hub 的强制要求从 8.3.1 升至 8.4.2，两个 CLI 的 help 冒烟测试通过。
- `compare_tcsp_generation.py` 对模板分数使用绝对 1e-12 容差，其余离散字段/顺序严格相等；
  原因是 Python 3.12 sum 精度变化（最大约 8.9e-16），未修改算法来重现 Python 3.9 的求和误差。
- 测试新增空格词表、加载错误、词表大小、默认 AIRSS 惰性导入及比较器严格性覆盖；27 项通过，无跳过。
- 旧版和新版均在 `.Structure-search` 生成 SrTiO3 的 8 个结构并匹配 3.1；升级前后完整检索、
  1,400 次编码/预测、候选元数据精确相同，晶格/坐标差为 0。初次 v5 默认词表加载造成 34 次编码、
  11 次预测变化，已定位并保留失败证据；适配原始词表解析后消除，未改词表或算法。
- 完整快照/校验/结果保存在 `reports/modulu_spilit/transformers-upgrade-20261105/`；
  `reports/modulu_spilit/tcsp-integration-analysis.md` 更新当前命令、依赖与历史试验。原源码、3.1 基准和核心执行接口不变。

**兼容影响**：TCSP 可选环境目标切换为 Transformers 5.22.1，仅支持原版 vocab.txt 词表约定；
未增加版本兼容分派，也未将 TCSP 注册到 AIRSS/Workflow/CLI/AP。

## 2026-11-05：TCSP 3.2 独立生成核心

- 新增 `generation/tcsp/{__init__,core,bertos}.py` 和 TCSP MIT 声明，公开 `TCSPResources`、
  `TCSPGenerator.generate`，返回未弛豫 Structure/来源、完整检索和预测序列；路径显式配置，模型延迟复用。
- 原正常价态算法和顺序保留；不支持的原错误回退、单元素分组及非法候选明确报错，无 CHGNet/外部执行。
  新推理使用官方 Transformers API，不复制/导入 GPLv3 BERTOS 源码；不打包权重/模板库。
- `pyproject.toml` 添加可选 tcsp 推理依赖及 MIT 声明包数据；按用户后续建议暂用原环境对照，未安装或升级包。
- `scripts/analysis/compare_tcsp_generation.py`、`tests/unit/test_tcsp_generation.py` 与
  `reports/modulu_spilit/tcsp-integration-analysis.md` 记录验证接口、测试及限制；产物在 `reports/modulu_spilit/stage3.2/`。
- 验证：`.TCSP` 下真实检索/筛选、1,400 次预测和全部 8 候选与 3.1 一致，评分/晶格/坐标最大差均 0；
  `.Structure-search` 只验证单元逻辑和 8 个 CIF 读写，缺推理依赖的一项测试明确跳过，真实推理未验证。
- 兼容影响：只新增独立 Python API/可选依赖，不修改 registry、AIRSS、Workflow、CLI、AP 或候选 schema。

## 2026-11-05：TCSP 3.1 原版未弛豫候选基准

- 新增 `scripts/analysis/tcsp_unrelaxed_baseline.py`，在已有 TCSP 环境中执行原 main.py，通过行跟踪
  捕获弛豫入口的全部候选，并跳过 CHGNet；保留原检索、氧化态、替换、评分与顺序，不修复原算法缺陷。
- 分析工具要求显式原码/参考/新输出目录，输出 CIF、逐候选 JSON、检索/氧化态序列和资源哈希；
  既有目录拒绝覆盖，原 TCSP 源码、资源、共享 CSV 及既有结果不变。正式 Generator/Workflow 无改动。
- `reports/modulu_spilit/tcsp-integration-analysis.md` 第 10 节记录实现、复跑方式、结果和范围；
  基准位于该目录的 `baselines/SrTiO3-topn1-20261105/`。
- 验证：真实 SrTiO3/topn=1 捕获 8 个未弛豫 CIF，与原 8 个结果的模板来源、取整评分及空间群标记一致；
  原环境和项目环境各 8/8 结构几何检查通过；5 个隔离单元测试通过。未执行弛豫、安装或下载。
- 兼容影响：仅新增分析脚本及工件，不改变正式 API、CLI、候选 schema 或科学参数。

## 2026-11-03：match 支持 generation/relax/both 与阶段汇总

- `evaluation/matching.py`、`matching_cli.py`、`evaluation/__init__.py`：增加 `--stage`，默认 relax，
  relax 只读 CONVERGED，generation 读取已提交输入，both 分别评价两阶段；不新增收敛状态参数。
- 默认 Top-N 从 1 改为全量（CLI `all`、Python `n=None`）；数值 N 只用于单阶段 relax，能量不足时为 unknown。
  原单独 selection/最低焓匹配 API 的默认 N=1 保留。统一 formula 规范化并拒绝重复 formula/reference。
- CELL 读取使用 ASE 的离线解析，pyproject 显式声明 ase；匹配标准/容差不变。
  `records.py` 的路径与提交校验允许复用已验证 manifest，仍逐候选校验工件哈希和 RES 完整性。
- 明细新增 stage/relax_status/evaluation；数据异常的 is_match 留空。所有输出按 formula/reference/stage 连续分组，
  生成在前、弛豫在后；success/fail 按阶段分组，unknown 仅保留于主表和新增 formula_summary.csv。
- 命中副本路径变为 `<目标>/generation/<formula>/原名.cell`、`<目标>/relax/<formula>/原名.res`。
  README、当前架构说明和顶层命令说明同步更新；已有数据、报告和科学计算不改写。

**兼容影响**：旧命令若需 Top-1 须显式写 `--top-n 1`；CSV 增加字段，异常不再写 False；
成功副本目录多一层 stage。CSV 主表/分组/汇总路径冲突会在匹配及写入前报错。

**验证**：临时提交库覆盖双阶段顺序、仅生成记录、未收敛终态排除、全量/Top-N、异常与真实未匹配区分、
分组汇总和按阶段导出、路径冲突、真实 CLI 子进程；使用 fake/临时结构，无生产访问或实际计算。
相关 matching/selection/records/output-layout/CSP 分析/workflow/importer 共 107 项测试通过，
包括 SIGTERM 后提交与恢复；实际 `cryox match --help` 和差异空白检查通过。

## 2026-11-03：报告目录分类归档

- 将 `reports/{benchmarks,memory,progress,slurm,imports,layout}` 整体移至 `reports/archive/`，未删除内容。
  当前 CSP 分析及 `matching/` 保留原路径，避免影响报告相对链接与分析复现入口。
- 新增报告首页、归档索引和按日期/任务名组织新输出的示例；主 README 的 imports/layout 路径同步更新，
  `.gitignore` 保留归档后旧 Slurm 输出的忽略规则。历史日志与 manifest 的原始路径作为执行证据保留。
- 兼容影响：访问历史报告需增加 `archive/` 路径层；正式结构、运行控制目录、CLI 默认行为均不变。

## 2026-11-03：匹配结构复制仅保留目录参数

- `evaluation/matching_cli.py` 移除 `--save-structures/--no-save-structures`，只通过
  `--structures-output-dir DIR` 控制复制；省略目录则只输出报告，不再推导默认结构保存目录。
- README、架构表及 CLI 测试同步更新。目录参数是路径，不接受布尔开关语义。
- 兼容影响：旧命令须删除两个保存开关；需要复制时显式提供目标目录。不影响匹配算法与文件布局。
- 验证：CLI 默认不复制、指定目录复制和移除开关拒绝解析，及原结构匹配回归测试。

## 2026-11-03：指定匹配结构输出目录自动启用复制

- `evaluation/matching_cli.py`：`cryox match --structures-output-dir DIR` 自动启用成功结构复制，
  不必再提供 `--save-structures`；显式 `--no-save-structures` 优先关闭。README 同步说明。
- 兼容影响：单独使用 `--save-structures` 仍写默认目录；未指定保存参数仍只输出报告。
  以前指定目录但未启用复制的命令，现在会实际复制命中结构；匹配、排序和目录布局不变。
- 验证：CLI 回归覆盖默认不复制、显式保存、目录自动保存及显式关闭；同时运行结构匹配测试。

## 2026-11-02：CSP 报告改为 formula 几何找回主口径

- 新增 `scripts/csp_formula_report.py`，由 `report_csp_analysis.py` 调用，复用逐候选匹配缓存，仅分析实际
  L1/L3/L5/L8 四个 CSV。按用户本次定义，任一可评价弛豫终态命中即为 formula 几何成功，包含
  NONCONVERGED；有收敛命中作为独立质量指标，未修改匹配阈值或重算候选匹配。
- 主报告成功数改为 43/26/14/6；收敛命中仍为 42/24/5/0。旧收敛口径报告保留到
  `appendix_candidate_analysis.md`，原统计文件继续使用旧口径，新增 `formula_*.csv/json` 明确新口径。
- 对 178 个 MP CIF 计算标准原胞原子数、点群操作数、组成熵与不等价位点；按 formula 比较成功/未匹配，
  并区分描述符多样性代理与真正的结构去重。正文改为五部分、三张目的明确的图和有证据的材料案例。
- 新报告入口默认复用候选附录；`--refresh-candidate-appendix` 可重建附录。CSV、参考、run 和记录集合哈希
  检查防止与已有匹配快照混用；原数据不变。

**兼容影响**：只有报告的主成功定义与输出布局改变；既有匹配 API、运行状态和历史候选缓存不变。
新增非收敛终态命中/缺失数据分类和常规晶胞到原胞的验证，避免将几何成功误写为优化成功。

**验证**：相关 24 项测试通过；18 个新增的仅未收敛终态命中 formula 各抽一个实际 RES，校验提交哈希并用
直接构造的 StructureMatcher 复核一致。四级 CSV、MP 参考、run 和全部提交记录集合与匹配快照核对一致。
原胞规模的总体相关与去等级均值后的秩相关分别报告，避免把等级混杂直接解释为因果。

## 2026-11-02：CSP 四等级离线匹配分析

- 新增 `scripts/analyze_csp.py`、`scripts/report_csp_analysis.py`，读取显式指定的现有四等级控制运行与
  CSPbenchmark 参考 CSV/CIF，复用项目 RES 读取、配置、提交记录与哈希校验；不执行生成、弛豫或 MP 查询。
- 逐候选使用 StructureMatcher.fit 的最大位点位移判据，计算严格/默认/宽松三组容差；独立记录解析、缺失、
  完整性和匹配异常。主弛豫指标只统计收敛候选，未收敛终态另列；候选率、任务成功率与同候选配对变化分开输出。
- 产物保存到 `reports/csp-analysis-20261102/`，含逐阶段压缩 CSV、任务清单、统计、问题事件、7 组 PNG/SVG 图
  与中文报告；manifest 固定源运行、输入/代码哈希、库版本和匹配参数。原始结构与已有工作树修改保留。

**兼容影响**：仅新增独立分析脚本与结果文件，不改变现有 CLI、匹配 API、提交格式或科学计算参数。
分析脚本主判据与现有 RMS 封装有明确区别，报告中说明；不将缺失终态转换为结构不匹配。

**验证**：新增晶胞/平移/缩放等价、成分与几何区分、匹配异常、候选/任务分母、配对变化、离线 CELL 读取及
工件篡改检查，相关 19 项测试通过；完整运行覆盖 178 个任务、178000 个候选，原始输入/备份/结果哈希校验通过，
分层抽取 65 个真实结构用直接构造的 StructureMatcher 复核一致。

## 2026-11-02：四等级结构与控制目录分离

- L8 结构由 `data/airss_structures` 移至 `data/csp_csv/L8_1000`；L1/L3 导入结果的独立 run 目录
  移回对应等级的公开结构目录；旧历史 run 不覆盖。
- L1/L3/L5/L8 控制目录统一为 `data/imported_runs/L*_1000`，L5/L8 生成控制记录保存到
  `generation-run/`。迁移更新 output_dir、冻结输入路径、配置哈希、公开 run 的 control_run 和所有权索引。
- L5/L8 本地脚本同步新位置；README 更新目录和实际线程设置。其他 CLI 默认目录保持原行为。
- 先锁定已完成运行，核对全部已提交工件哈希，再通过同文件系统重命名移动；候选记录不改写。
  原始配置、移动日志与计数保存在 `reports/layout/20261102-unify/`。
  原有 L5 不完整结构副本及 L1/L3 重复生成副本移入 `data/csp_csv/.layout-backup-20261102/`，不删除数据。

**兼容影响**：以前的控制目录不再作为入口；使用 `data/imported_runs/L*_1000` 查询、筛选与匹配。
历史日志中的绝对路径作为原始执行证据保留；没有修改科学参数或重新弛豫。

**验证**：16 项 output-layout/selection 回归、临时目录的路径/哈希/筛选/拒绝覆盖验证；
真实四等级移动前逐提交核对工件哈希，移动后核对引用与计数，并执行每等级一次只读筛选。



## 2026-11-02：按等级批量导入 L1/L3 历史结果

- 扩展 scripts/import_legacy_run.py：增加 --source-root、--run-map、--backend，明确选择每 formula 的旧 run ID；
  保留单 formula Python/CLI 入口。批量复制与校验最多 4 个独立进程；每等级原子发布一份只读 schema-2 运行，
  沿用原候选 ID 和 RES 字节。
- 保留源 run/summary 到 inputs/legacy，记录源输入与结果哈希；历史已知失败缺失结果记 INVALID，
  无失败证据仍记 GENERATED。逐 formula 校验原 summary 计数，不一致拒绝发布；源数据不变。
- L1/L3 导入位置为 data/imported_runs/L1_1000 与 L3_1000，原 data/csp_csv 结果保留；
  不增加 evaluation 旧格式分派，不运行生成/弛豫。README 补充批量导入和匹配入口。
- 新增等级导入、失败计数、显式选择、完整性不匹配原子回滚及未完成源拒绝测试。

**兼容影响**：不改变现有计算结果格式或匹配算法；新增导入副本可通过单个 --run 读取全等级。
另提供规范化 formula 的匹配 CSV 副本，保留 original_formula 与原参考结构路径，不修改原 CSV。

**验证**：21 项 importer/selection/matching 回归通过；实际逐公式计数与复制文件哈希核对，
90 个 formula 原始结果保留，导入副本全部通过发布前完整性校验；每等级进行一次 MP 参考匹配读取验证。

## 2026-10-31：L8_1000 本地弛豫脚本

- 新增 scripts/relax_L8_1000_local.sh，沿用 L5 脚本：读取 L8.csv、重放 data/airss_structures 已有候选，
  每公式最多尝试 1000 个，20 workers、OMP=2、MKL=1、chunk=1，其余优化参数不变。
- 核对生成 manifest：L8_1000 是控制目录，结构根目录为 data/airss_structures（44 formula×1000）。
  使用该结构根目录及独立控制目录 .workflow/relax-symmetrix-L8-1000，重复执行自动续算；README 增加入口。
- 验证 bash 语法及 fake CLI 新建/恢复参数；未启动计算，未修改模型、候选或现有 L5 脚本。

## 2026-10-31：修复 Symmetrix JIT 默认落在 NFS 的回归

- ap.py 默认 JIT 改为用户私有节点本地 /tmp/cryoxplorer-<uid>/symmetrix-jit；模型转换 JSON 保留原位置。
  新增权限/所有权/符号链接与 RENAME_NOREPLACE 预检，显式不支持的缓存不再消耗模型加载资源。
- AP 启动日志增加 cpu_affinity 与有效线程/缓存环境；补充 JIT 错误识别；科学配置、ID/schema 和目录保持不变。
- 新增缓存失效前置与安全边界测试，更新原生集成断言；161 项测试通过，NFS 上四次真实双核验证完成。
- 按用户授权删除 L5_1000 的所有 relax 目录与失败弛豫控制目录；诊断证据在 reports 外置保留，
  生成库与其他保留文件全量哈希验证。详见 L5-failure-20261031-011523/deletion-plan.json 和 deletion-result.json。

**兼容影响**：默认 JIT 不再位于 formula/.cache/jit；显式缓存需私有且支持原子不覆盖重命名。
不改动已安装 AP/Symmetrix、模型和优化参数；正式弛豫需用户重新启动。

## 2026-10-31：L5_1000 已有候选的本地弛豫配置

- 新增 scripts/relax_L5_1000_local.sh：读取 L5.csv 和已有 generation 候选，复用原输出根目录，
  每公式最多尝试 1000 个，不设置成功数量目标，不调用生成流程。输入耗尽时结束，不补生成。
- 顶部集中设置模型、20 workers、OMP/MKL 各 1、chunk=1、FIRE/fmax=0.1/200 步、0.001 GPa、600 秒超时。
  固定控制目录存在时调用 resume，支持额外 CLI 参数；新增 README 操作说明。
- 无 Python API/schema/默认行为变更；未启动生产弛豫，未创建生产运行或改写已有候选。

## 2026-10-30：Rich 紧凑进度与只读监视

- 新增 progress.py：两个固定进度条、5 秒 formula 轮播、实际生成/失败数与增量速率；重定向输出采用 30 秒摘要。
  成功目标按收敛数、固定预算按尝试数；重放受输入长度限制，恢复后的速度不包含历史完成量。
- execution.py 主进程轮询 futures 并统一显示；保留 CPU 槽位、日志、信号转发及恢复语义。
- CLI 新增 status --watch 与 --no-progress；watch 不启动/取消 worker，Ctrl-C 只退出观察。
  watch/json 互斥，普通 status JSON 不变；全部终态后 watch 自动退出，异常终态返回非零。
- slurm/status.py 支持显示层使用的 10 秒调度缓存，快照仍每秒读取；锁探测改为共享读锁以支持当前 NFS4。
- pyproject.toml 显式声明 rich 依赖；README/架构文档补充使用及观测边界。

**兼容影响**：无计算配置、目录、记录 schema 或成功判据变更。默认本地终端增加进度；--no-progress 保留原退出提示。
现有运行无需重启即可用 watch 接入；Slurm 提交仍直接返回，需另行 watch。

**验证**：157 项单元测试通过；最终详情文案调整后 14 项受影响测试复测通过。
实际通过只读 watch 接入当前 NFS4 上的 L5 运行，退出后 worker 数和生成增长正常；CLI help、AST 与 diff 空白检查通过。
未启动新生产计算或提交 Slurm 作业。

## 2026-10-30：恢复旧结构目录和 AIRSS 命名，保留统一执行内核

- `records.py`、`workflow.py`：候选使用 native ID，attempt 只用于内部记录；恢复 generation、generation-orig、
  relax/backend/run_id、fail 和固定公式 seed。提交记录移至控制目录 records；持久化发布 intent 支持中断重入并拒绝覆盖。
- `cli.py`、`scripts/run_local.sh`：新增 --output-dir / OUTPUT_DIR；默认结构根目录 data/airss_structures，
  控制目录默认 output/.workflow/ID，--run-dir 显式覆盖控制位置。已有公式目录不允许开始第二次新搜索。
- `ap.py` 日志恢复 ap.log；checkpoint 输出 run.json/summary.json，终态生成 packed.res；只生成不创建 relax。
  `evaluation/selection.py` 根据提交记录路径读取 RES，不根据 c 编号拼接结果文件名。
- `scripts/import_legacy_run.py` 保留原名；新增 restore_workflow_layout.py 离线复制旧 schema-1 数据，校验哈希并恢复 TITL。
  源数据保留，新副本只读，可用于评价或下一次显式重放。
- 更新目录、碰撞拒绝、发布中断、CLI、同库重放、迁移和原生集成测试；执行/线程/计数规则不变。

**兼容影响**：控制与候选 schema 从 1 升至 2；旧统一 Workflow 先在原版本完成在途任务，再离线迁移。
恢复公开文件布局，不恢复旧阶段 API/调度体系；run_id 启动时固定，不使用随候选库增长而变化的哈希。
已有 L3_1000 不修改；未默认运行任何生产迁移或正式搜索。

**验证**：最终 146 项单元测试与 1 项原生集成测试通过，覆盖目录/原名、同库重放、发布中断、
跨运行冲突、迁移哈希与 Slurm array 状态；
真实 AP/Symmetrix 在临时目录完成两个 Si 候选，确认旧布局下 RES、可选 extxyz、ap.log 和缓存权限。
CLI --help、Python AST、bash -n 和 git diff --check 通过；未提交真实 Slurm 或运行完整 500 结构实验。

## 2026-10-30：0.2 统一目标 Workflow，删除阶段执行体系

- 新增 `workflow.py`、`records.py`、`worker.py`、`ap.py`：formula 单写入者循环、严格成功计数、预算停止、
  有界原生 AP search/relax、结果原子提交、中断恢复和进度重建。默认目标 500，最多 10000 次尝试。
- 合并 preset/config、资源槽位/本地执行器；保留并收窄 Slurm scheduler/execution/status，使用同一 worker。
  新 CLI 为 run/resume/status，删除 generate/relax/slurm 阶段入口、专用 plan/worker/service/compatibility 转发。
  源码由重构前 55 模块/6859 行收敛，退役 27 个旧文件；不修改或清理正式结果。
- 一份 run.json 冻结配置、CSV/seed 字节、模型哈希、AP launcher 哈希及版本；不再维护多种 plan schema/任务 TSV。
  候选只存一次原始输入与结果，取消默认 packed.res、chunk/shard 多层复制与汇总。
- 本地自动/显式线程、互斥 CPU 槽位、原生内存进程隔离继续保留；AP 输出直接落盘。
  默认 Symmetrix cache 位于运行/公式目录，避免不可写 HOME，JIT 按公式隔离。
- selection/matching 改为显式 --run，支持读取运行中已提交的收敛结果；结构复制改为显式开启。
  formula 规范化收敛到 datasets/schema，移除删除计量数字 1 的旧分支。
- 新增只读旧数据导入脚本和集中参数的 run_local.sh，移除旧 L1/L3 阶段脚本及组合 plan 示例。
- 替换已退役 API 的测试，保留数据/评价算法/锁回归，新增统一循环、完整性、worker/Slurm 和 opt-in 原生集成测试。

**兼容影响**：这是明确的不兼容迁移，版本 0.2.0；旧 Python 生成/弛豫 API、Schema 2/3/4 计划不可直接恢复。
先等旧作业完成或按原环境处理，再显式导入已有候选/结果。导入运行不计算、不猜测未知收敛或模型来源。
原模型、数据集和正式结果保留。成功数量按候选 ID，不等同晶体去重；达到预算但未达目标记录 STOPPED。
本轮按用户收窄范围，不增加 DFT、模型训练或迭代生成接口。

**验证**：134 项单元测试和 1 项显式原生集成测试通过；真实集成连续运行两个临时 Si 候选，验证进程回收、
私有 JIT 缓存复用和 RES/可选 extxyz 留档。最终留档修订后受影响的 31 项测试复测通过。
AST、bash 语法和 git diff 空白检查通过；未提交真实 Slurm、未运行完整 500 结构目标或长期内存实验。

## 2026-10-29：统一弛豫参数、分片和执行器（第四批）

- 文件：新增 `relaxation/{specs,plan,execution,worker,status}.py`、`slurm/{execution,relaxation}.py`、
  公共 `inputs.py`/`plans.py`/`execution.py` 和 `tests/unit/test_relaxation_execution.py`；调整
  relaxation config/CLI/runner/公开导出、Slurm plan/CLI/worker/status/templates、locking、generation 适配与相关测试；
  更新 README 和架构文档。
- 新 `cryox relax --formula/--csv --executor local/slurm --workers N` 使用相同科学参数与 shard/chunk/batch 语义，
  本地单公式也能按 shard 并行，复用 CPU 槽位和同一 runner。preset 名称、calculator 校验与 AP 映射收敛到 spec。
- Schema 4 冻结候选/模型哈希、有效配置和 shard 映射；executor/workers 不参与 plan 身份。
  新增 RelaxationPlan、plan_relaxation、save_relaxation_plan、execute_relaxation_local、create_relaxation_config API。
  新 torch-sim 默认有效 chunk 至少等于 batch；旧 preset 数值与旧入口保持不变。
- 共用计划持久化、本地进程管理及 Slurm array 依赖链；旧 generation API 通过适配保留。
  新增共享/排他锁配合，防止旧整公式执行与 shard 竞写。重验输入，复用旧平铺/working 结果，只补算缺失候选；
  中断能终止 AP 独立进程组并恢复。全局 summary/run 增加收敛和步数指标，旧 attempt 成本保留。
- 新 run 增加 `model-provenance.json`，拒绝同路径不同模型内容复用同一 run；旧结果缺失历史哈希时沿用原兼容原则。
  旧 Schema 2 计划可用 `--relaxation-config BACKEND=JSON_PATH` 传递完整配置，显式 CLI 覆盖优先。

**兼容影响**：旧公式级 Python API/CLI、预设数值、run ID 算法、Schema 2/3 和候选/结果目录保留。
新统一入口使用规范化 formula、有效 chunk/线程和 Schema 4；有效配置改变仍按旧规则生成不同 run ID。
非法非有限数值和错误字段类型现在提前拒绝；没有新增真实模型依赖或网络操作。
验证：`tests/unit` 全套 258 项通过，包含新增弛豫执行模块、生成/Slurm、数据层、评价与旧 API 回归；
旧 run ID 和 Schema 2 身份基线、AIRSS 源文件 SHA-256、语法及 `git diff --check` 均通过。
未运行真实模型、GPU 或集群作业。

## 2026-10-29：生成批量输入、本地并行和统一执行器（第三批）

- 文件：新增 `generation/{plan,execution,worker}.py`、`slurm/generation.py`、
  `tests/unit/test_generation_execution.py`；调整 generation CLI/planning/service/公开导出、Slurm
  plan/worker/templates/scheduler/status/CLI，以及相关测试、README 和架构文档。
- 新增统一 `cryox generate --formula/--csv --executor local/slurm --workers N`，支持重复输入、规范化去重、
  完整预检、dry-run 和调度参数隔离。新入口默认 exact；旧单公式用法的原命名和 at-least 默认值保留。
- 新 generation-only Schema 3 冻结 CSV、模板和有效配置，两个执行器共享任务与 service；
  executor/workers/调度参数不进入计划身份。公开新增 GenerationPlan、plan_generation、save_generation_plan、execute_local。
- 本地使用受 CPU 数限制的独立子进程，统一单线程子环境；记录逐任务结果，失败继续，中断停止进程组并保留 staging。
  Slurm 用 afterany 连接 array 批次限制总并发，提交快照增加可选 task_offset；状态查询据此映射局部索引。
- 原调度管理命令支持 Schema 3；产物状态与公式锁一致，本地运行可被 watch 识别；失败 staging 可显式 retry，
  部分库仍需人工检查。部分任务不能提交时保留其余提交记录并返回非零。

**兼容影响**：AIRSS 算法和低层 API、原候选布局、旧 Schema 2 JSON/TSV/身份规则均保留。
Schema 3 修复括号公式的多位计量数展开，TSV 列表字段使用 JSON；旧计划不自动转换。
新统一入口按规范化公式选择目录，旧原始命名库需通过旧单公式入口访问，或显式迁移到新的输出根目录。
并发链仅适用于新的生成专用计划；Slurm 提交需要节点可见的冻结计划与运行环境，未增加 SSH 上传。
验证：新增生成执行测试及 generation、Slurm、顶层 CLI、锁、relaxation runner 共 146 项通过；
AIRSS 源文件 SHA-256 不变，Schema 2 规范化 identity/task ID 基线、语法和空白检查通过。未提交真实 Slurm 作业。

## 2026-10-29：生成公共配置、规划与发布服务（第二批）

- 文件：新增 `generation/{contracts,config,registry,candidates,planning,service}.py`；调整
  `generation/{generator,cli,__init__}.py`、`slurm/{plan,worker,cli}.py` 及相关 generation/Slurm 测试；
  更新 `README.md` 和架构文档。`generation/airss.py` 保持未修改。
- 公共 service 统一公式锁、staging、输入快照、候选校验、显式失败归档和原子发布；本地 CLI 与 worker 只转换请求。
  新增受管 Python API `generate`、`GenerationRequest`、`AirssConfig`、`GenerationPolicy` 和配置 factory。
- 新库增加 `generation.json`，保存源配置、输入和候选哈希；旧完整库不要求补写 manifest。
- 本地 CLI 新增 `--existing-policy`（默认保留 `at-least`）与 `--retry-incomplete`；worker 和 service 默认 `exact`。
  两边新生成结果均要求精确数量。失败不再向本地正式目录留下部分库；已有零候选目录拒绝覆盖。
- Slurm 公式规划移入 generation，保留原 task/plan 身份规则及旧 generation_config 缺失时的 AIRSS 回退。
  plan 与本地共用 typed config 校验；执行时检查已保存 seed 哈希并使用内容快照。

**兼容影响**：保留旧 CLI 和低层 Python API、AIRSS 参数与算法、产物目录和 Schema 2；新 manifest 是附加工件。
旧本地零候选目录需人工检查后再运行，损坏文件不再计作可复用候选。输入模板变化将阻止旧计划新生成，完整旧库仍可跳过。
本地批量并行、executor CLI 及高层 Slurm 对 `BLOCKED` generation staging 的 retry 筛选留待后续批次。
验证：generation、Slurm、顶层 CLI、文件锁及 relaxation runner 共 118 项功能/回归测试通过；
fake AP 跨入口逐文件对照和重构前 identity 哈希对照通过，AIRSS 源文件 SHA-256 不变，`git diff --check` 通过。

## 2026-10-29：生成执行统一契约（第一批，设计基线）

- 文件：`docs/architecture-evolution.md`、`docs/module-change-history.md`。
- 固定本地与 Slurm 的生成参数映射、输入规范化/去重、任务并发含义和候选库行为矩阵。
- 明确公共规划和 generation service 负责算法配置、锁、staging、恢复、校验与发布；Slurm 负责调度。
  目标统一入口为 `cryox generate --executor local/slurm`，本批不实现新 CLI 参数。
- 记录 exact/at-least 的显式已有库策略、旧本地超量跳过与 Slurm 精确计数的差异，以及空目录、失败 staging、
  AP 失败和发布冲突的目标行为；第一批不改变现有策略。
- 将入口、实现和数据兼容分开：重复业务实现应收敛到同一服务；重复语法在调用方迁移后可移除，
  调度管理/worker 入口及已有计划和候选的兼容不能随之直接删除。列出已知脚本调用与后续测试缺口。

**兼容影响**：仅更新设计契约；Python API、CLI、默认值、退出码、数据布局和 Schema 2 身份计算均不变。
目标接口和默认策略尚未实现；现有测试通过只证明当前基线，不代表已完成跨 executor 功能对齐。
验证：generation 与 Slurm 七个相关测试文件共 42 项通过，文档差异通过 `git diff --check`。

## 2026-10-29：本地 Symmetrix 进程回收

- 文件：`relaxation/runner.py`、`relaxation/cli.py`、`scripts/relax_L1_1000_local.sh`、
  `tests/unit/test_relaxation_runner.py`、`tests/unit/test_relaxation_cli.py`。
- 修复本地 `relax_formula` 忽略 `process_chunk_size` 的问题：Symmetrix 按配置分批启动 AP，
  默认每个结构使用独立 AP 进程，进程退出后及时发布该批结果，继续复用同一公式级 CPU 槽位。
- 本地 CLI 新增 `--process-chunk-size`，脚本集中提供 `PROCESS_CHUNK_SIZE=1`。
  `run.json` 和 summary 增加 `execution_chunk_size`、`ap_process_count`，后者统计当前 attempt 启动次数。
- 一个 attempt 的 `ap.log` 连续保留；发散检测和失败分类限定到当前批次日志，普通缺失/执行错误停止后续批次，
  SIGTERM 保存已发布结果并停止启动新批次。原有单 candidate 发散可归档到 fail 后继续。

**兼容影响**：默认配置值及 run ID 哈希规则未变，原平铺目录和 `.working` 结果仍可用
`--retry-incomplete` 续算；Slurm 批次和其他本地 backend 保持原调度方式。Symmetrix 重复初始化开销增加，
单进程跨候选的内存累积被限制在配置批次内；改变 `process_chunk_size` 仍按原规则改变 run ID。

## 2026-10-29：本地弛豫自动 CPU 槽位

- 文件：`relaxation/resources.py`、`relaxation/runner.py`、`relaxation/cli.py`、
  `scripts/relax_L1_1000_local.sh` 和对应 resources/runner/CLI 测试。
- 本地 CPU 任务按当前进程允许的逻辑 CPU 集合、任务数、最大并发及 OMP/MKL/Kokkos 线程预算分配不重叠槽位。
  AP 经 `taskset` 启动，槽位在成功、失败或异常后归还；超出可用 CPU 的线程请求在创建结果目录前拒绝。
- 新增 CLI `--auto-threads`、Python `relax_formulas(..., auto_threads=True)`；与 CLI `--omp-threads` 互斥。
  自动模式以显式 MKL 需求为最低预算，按实际槽位数均分 CPU，并将有效 OMP/Kokkos 线程数写入运行配置。
- 本地脚本开头集中提供 `MAX_WORKERS`、`OMP_THREADS`、`MKL_THREADS`，默认仍为 20/1/1；
  命令行同名选项保留覆盖能力，`--auto-threads` 会省略脚本的 OMP 线程参数。
- `relax_formula` 增加可选 keyword-only `cpu_slot`，用于调度层传入资源；`run.json.environment.cpu_ids`
  记录分配的 CPU 编号，`command` 记录 taskset 包装，summary 的 `allocated_cpus` 反映实际槽位大小。
- 本地槽位将 `OMP_PLACES` 设为 `threads`，移除子环境中的全局 `GOMP_CPU_AFFINITY` / `KMP_AFFINITY`，
  避免旧放置列表指向槽位外的 CPU；父进程环境不变。

**兼容影响**：显式线程配置、旧调用位置参数、结果格式和 run ID 哈希规则保留；CPU 编号不参与身份哈希。
自动模式改变有效线程配置时，按原规则生成不同 run ID。本地 CPU 路径新增 Linux `taskset` 依赖；
Slurm shard 和 CUDA 路径保持原资源调度。运行中的旧进程需重启才能采用新分配方式。

## 2026-08：基线模块与数据契约

### datasets / benchmark

- Materials Project 获取、分析、抽样和导出迁入 `airss_benchmark.datasets`，旧 `scripts/` 仅作兼容入口。
- CSV 精简为材料 ID、约简化学式、CIF 和来源；候选池改为 Summary API 中全部未弃用材料；API key 改读 `MP_API_KEY`。
- benchmark 输出统一为 `data/benchmark/<dataset>/{csv/,references/}`，CSV level 与参考 CIF 目录一一对应。

**影响**：下游按规范化 formula 去重；不再依赖 Robocrys 二次下载或重复总清单。旧脚本仍可调用，但新代码应使用 datasets API。

### generation

- 新增 `bbm`、`airss-generate` 和单公式 Python API；通过 `ap --build-only` 生成冻结候选。
- 候选保存到 `generation/`，原始 `*-orig.cell` 保存到 `generation-orig/`；generation 检查文件类型、非空性和数量，输入哈希由 relaxation `run_id` 阶段计算。
- generation API 不再接收批量 CSV；批量读取、去重和任务分配由 Slurm planner 完成。

**影响**：同一 formula 只生成一份候选库；CLI/Slurm 对完整库跳过、对不足库拒绝静默追加，正式实验依赖实际结构而非随机种子 alone。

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

## 2026-09-24：datasets Input Data Layer 第一阶段

### `src/cryoxplorer/datasets/schema.py`、`reference.py`、`builder.py`、`dataset_cli.py`

- 新增标准 dataset schema：`system_id/source/material_id/formula/composition/structure/reference_cif/metadata`。
- 新增 `build_dataset()`，按“读取 → 规范化 → 本地 CIF/已有 reference 优先 → 可选 MP 补全 → 验证 → 原子写入”生成
  `dataset.csv` 和 `references/`。
- 新增 `get_mp_references_structure()` Python API；同一 reference 引擎同时服务 `cryox getref`，支持可选的
  `--output-dir`、`--output-csv` 和 `--missing-csv`，默认原地更新输入 CSV。
- 新增 `cryox dataset build`，用于构建完整标准 dataset；顶层 `cryox getref` 作为旧 CSV 的轻量迁移入口。
- 用户 CIF、MP 查询结果和结构 JSON 在发布前统一做组成、路径、唯一 ID 和可解析性校验；matching 不访问 MP，仍只消费
  `formula/reference_cif`。

### 兼容性与影响

- 现有 `cryox benchmark`、`cryox match` 和 `scripts/download_mp_references.py` 保留，旧调用方式不受影响；旧脚本暂作为
  兼容入口，新代码应使用 datasets API 或新 CLI。
- 新标准 dataset 的 `reference_cif` 是相对于 `dataset.csv` 的路径，可直接传给现有 matching 流程。
- 新增模块不引入第三方依赖，也未修改 StructureMatcher、能量排序和 Slurm 调度逻辑。

### 验证

- 新增 `tests/unit/test_dataset_builder.py`、`tests/unit/test_dataset_cli.py`，覆盖本地 CIF、MP fallback、CSV 原地补全和
  CLI 转发。
- 完整测试：`123 passed`；benchmark 定向测试另覆盖内嵌 `cif_string` 输入被拒绝和 formula 去重。

## 2026-09-24：benchmark 元数据 CSV 兼容

### `src/cryoxplorer/datasets/benchmark.py`、`src/cryoxplorer/datasets/cli.py`

- `cryox benchmark` 收敛为两种输入：`--source mp` 从 Materials Project 全库获取，或 `--source csv` 读取仅含
  `material_id`、`formula` 或 `pretty_formula` 的元数据 CSV，并通过 `MP_API_KEY` 补齐结构。
- 曾短暂将 CSV 行同时存在 formula 和 `material_id` 时的查询顺序调整为 formula 优先；该实验性调整已在
  2026-09-28 恢复为 material ID 优先，详见下方记录。
- benchmark 进入复杂度分析前按 reduced formula 去重；同一 formula 的多个候选优先保留 `energy_above_hull` 最低者，保证每个
  formula 只对应一个 `ref_<formula>.cif`。
- 分级 CSV 字段统一为 `source,material_id,formula,reference_cif,difficulty,complexity_score,n_atoms,n_elements,`
  `n_inequivalent_sites,crystal_system`，移除 benchmark 输出中的 `system_id`。
- 参考结构文件统一命名为 `ref_{formula}.cif`；复杂度、分级和抽样算法未修改。

### 兼容性与验证

- `scripts/download_mp_references.py` 不变；benchmark 不再接受内嵌 `cif_string` 输入。
- 新增 metadata CSV fake-MP 测试；benchmark 单元测试通过。

## 2026-09-24：datasets 内部结构精简

### 变更

- 新增 `src/cryoxplorer/datasets/mp.py`，集中 `DEFAULT_MP_TIMEOUT`、共享定向 MP Summary 查询、material ID、能量和结构文档归一化；benchmark 全库分批获取策略仍由 `benchmark.py` 管理。
- `schema.py` 接管通用结构转换和安全文件名处理，解除其对 `benchmark.py` 的反向依赖。
- `benchmark.py` 继续只负责 benchmark 数据读取、复杂度计算、分级、抽样和导出；`reference.py` 继续负责 reference
  解析、选择和发布，两者复用相同 MP 基础函数。
- `cli.py`、`dataset_cli.py` 和 Python API 的 MP timeout 默认值统一引用同一常量。

### 原因

- benchmark/reference 原有两套 MP 查询、文档字段读取和无效能量处理，容易在 API 字段或容错规则变化时产生漂移。
- schema 依赖 benchmark 与数据层职责相反，增加了循环依赖风险和理解成本。

### 影响与迁移

- 公共函数名称、参数、默认值、CLI 参数、计算逻辑、CSV/CIF 格式和文件路径均不变，调用方无需迁移。
- `cryoxplorer.datasets.benchmark` 仍可导入 `normalize_material_id`、`normalize_structure` 和 `safe_name`，兼容现有脚本。
- 未新增第三方依赖，也未修改 generation、relaxation、evaluation 或 Slurm。

### 验证

- datasets、顶层 CLI 和旧 MP 下载脚本相关测试共 `23 passed`；此前完整测试为 `123 passed`。

## 2026-09-28：恢复 benchmark 的 material ID 优先查询

### 变更

- `cryox benchmark --source csv` 恢复原有查询顺序：有效 `material_id` 优先精确查询；仅在没有有效 MP ID 时使用 formula 查询。
- 同一 formula 的去重和最低 `energy_above_hull` 选择仍保留，用于保证每个 benchmark formula 只有一个参考结构。

### 兼容性与验证

- formula 与 material ID 同时存在时恢复原有 material ID 语义；只含 formula 的 CSV 行行为不变。
- 新增回归测试覆盖 material ID 优先和无 material ID 时的 formula fallback。

## 2026-09-28：benchmark 缺失 reference 诊断输出

- `cryox benchmark --source csv` 找不到有效参考结构时，先打印对应的 `formula` 和 `material_id`，再保持原有异常行为。
- 新增回归测试验证诊断字段输出；未改变筛选、查询和失败判定逻辑。

## 2026-09-28：benchmark 输出顺序稳定化

- `select_structures()` 在保持原有难度分级和随机抽样结果不变的前提下，按 `complexity_score` 升序、`material_id`
  作为并列排序键整理最终结果。
- 影响仅限结果行顺序，便于检查和后续分析；CSV 字段、抽样数量和结构内容不变。

## 2026-09-28：benchmark 默认四级难度划分

### 变更

- `cryox benchmark` 的 `--levels` 改为可选；MP 和 CSV 两种输入在未指定时，按复杂度升序将全部有效结构尽可能平均分为
  `L1.csv`、`L3.csv`、`L5.csv`、`L8.csv`。
- 显式指定 `--levels` 时仍使用原有 L1-L8 百分位分级、随机种子和 `--per-level` 抽样逻辑。

### 影响与迁移

- 不指定 `--levels` 的命令输出数量由输入结构总数决定，四组大小最多相差一个结构；`--per-level` 在该模式下不参与选取。
- 需要固定抽样数量的既有命令应显式增加 `--levels ... --per-level N`。

### 验证

- benchmark、datasets CLI、reference 下载和顶层 CLI 相关测试共 `32 passed`；帮助输出已确认 `--levels` 为可选参数。

## 2026-09-28：datasets P1 路径与幂等性硬化

### 变更

- `cryox getref` 生成的 `reference_cif` 统一相对于输入 CSV 父目录；默认输出到 CSV 同目录时不再多写一层目录名。
- reference 发布统一使用 `CifWriter` 规范化内容；已有文件也按解析后的规范化内容比较，允许注释和排版不同但结构相同的幂等重试。
- `build_dataset()` 在任何 reference 目录或 CIF 写入前检查已有 `dataset.csv`，避免未指定 `--overwrite` 时留下部分输出。
- benchmark 元数据 CSV 将 Pandas `NaN` 视为空值，可正常回退到 `pretty_formula` 等备选列，也不再输出字符串 `"nan"` 的 source/material ID。
- formula fallback 查询 MP 后，行内 `material_id`、reference 文件名和 metadata 统一使用真实选中的 MP ID。
- 旧 MP 下载脚本直接从 `datasets.mp/schema` 导入共享 helper，不再依赖 `benchmark.py` 的传递式导出。
- 删除 benchmark CLI 中不可达的 levels fallback、冗余的 `AUTO_LEVELS` 别名和 `load_dataset()` 中不影响结果的列顺序判断。

### 兼容性与风险

- CLI 参数、标准 dataset schema 和 benchmark 分级算法不变。
- 新发布的 reference CIF 保留晶体结构，但不保留源 CIF 的注释和原始排版。
- 非 `mp-*` 旧 ID 通过 formula fallback 命中 MP 时，输出 `material_id` 会改为真实 MP ID；这是对先前 provenance 不一致的修正。

### 验证

- 新增回归测试覆盖 getref 默认路径、非规范化用户 CIF 二次构建、输出冲突无 reference 副作用、Pandas 空值和非 MP ID fallback。
- 通过 `compileall` 和基于项目 Conda 环境的五个定向临时目录验证；当前可用环境未安装 `pytest`，未运行完整测试集。

## 2026-09-28：generation 模块边界收敛

### 变更

- 新增最小 `GenerationBackend` Protocol、内置后端名列表和 `create_generation_backend()` 统一选择入口；
  现有 `GenerationResult` 字段和 `generate_formula()` 签名保持不变。
- AIRSS seed 准备、AP 调用、Slurm array 环境和原始 CELL 归档移入单独的 `generation/airss.py`。
- generator、CLI、Slurm status 和 relaxation 的四套候选扫描收敛为 `list_candidate_cells()`：统一排除目录、
  空文件和 `*-orig.cell`，并保持稳定排序。AIRSS/Slurm 继续使用 formula 前缀，relaxation 保留接受非前缀
  第三方候选的兼容行为。
- Slurm generation worker 直接调用 `AirssBackend`，不再构造 CLI 字符串参数；锁、staging、失败归档和
  原子发布仍由 Slurm 层负责。
- 删除无调用的 CLI formula validation、重复候选计数/扫描代码以及不可达的 candidate stem 重复检查。

### 架构取舍

- generation 仅保留 `__init__.py`、`cli.py`、`generator.py` 和 `airss.py`；未增加可变 registry、service、request 对象、
  `candidate_library.py` 或 `backends/` 子包。
- 第二个 generation backend 可作为独立模块实现 Protocol，并在统一构造函数中增加显式分支；后端数量较多或
  确有外部动态注册需求时，再升级为 registry。

### 兼容性与验证

- `cryox generate` 新增可选 `--backend`，默认值和当前唯一可用值均为 `airss`；原有参数、AIRSS 命令、
  候选库跳过/拒绝追加策略、目录格式和原有包级公开 API 不变。
- 空 `.cell` 不再被 CLI 误计为有效候选；这与 generator、status 和 relaxation 的既有规则一致。
- generation/Slurm/relaxation/CLI 定向测试 `47 passed`；完整单元测试 `136 passed`。

## 2026-10-20：Symmetrix 启动耗时和线程环境优化

### 变更

- `src/cryoxplorer/slurm/templates.py` 为 Symmetrix 任务设置 `KOKKOS_NUM_THREADS`、OpenMP 绑定变量，并按
  array element 隔离节点本地 `SYMMETRIX_JIT_CACHE`。
- `src/cryoxplorer/relaxation/runner.py` 在没有外部覆盖时使用 array element 级 JIT 路径，记录 Kokkos/OpenMP 环境，
  并在 chunk summary 中增加 `startup_seconds` 和 `optimization_seconds`。
- `process_chunk_size` 默认和现有计划行为不变；`chunk=1` 仍可作为高风险 formula 的内存保护配置。

### 原因

- 现场 Symmetrix chunk 的墙钟时间约 15 分钟而 CPU 时间只有十几秒，首个 `FIRE` 行在启动后约 14 分钟出现；固定 JIT
  缓存和不完整线程环境会放大 array 并发下的等待。

### 影响与迁移

- 旧 plan schema 和已有 run 目录仍可读取；新重试任务会记录新的 JIT 路径和线程环境。
- 显式设置 `SYMMETRIX_JIT_CACHE` 的调用方继续拥有覆盖权。任务级缓存会减少锁竞争，但可能增加首次编译和临时磁盘占用。
- 新 summary 字段是可选诊断字段，不影响旧状态读取。

### 验证

- 更新 relaxation runner 和 Slurm worker 单元测试，覆盖 array 级 JIT 路径、Kokkos/OpenMP 环境和 Symmetrix sbatch 模板。
- `git diff --check` 通过；实际计算节点 pilot 仍需比较首个 FIRE 时间、MaxRSS、CPU 利用率和缺失结果数。

## 2026-10-14：Symmetrix 发散长尾保护

### 变更

- `src/cryoxplorer/relaxation/runner.py` 在 AP 运行期间轮询日志；检测到 `ComplexWarning`、非有限 FIRE 数值或超阈值
  能量/力时终止 AP 进程组，并将候选归档到 `fail/`。
- 多结构 chunk 被终止后，已发布的有效结果保持不变，未解析候选自动拆成单结构 chunk 继续；chunk 汇总记录实际
  chunk 数量和发散原因。Symmetrix 在未提供 Slurm array 环境时默认使用节点本地 JIT 路径，并把该路径写入 `run.json`。
- `tests/unit/test_relaxation_runner.py` 新增无 Slurm 环境、单结构“日志停止但进程不退出”和多结构 chunk 恢复测试。

### 原因

历史 Symmetrix 记录显示，FIRE 日志在数值发散后停止，但 AP 仍在最终能量/力/应力评估或异常几何计算中占用 CPU，
导致顺序 chunk 长时间不能切换；共享/NFS JIT 缓存则会造成启动失败或额外等待，属于独立问题。

### 影响与迁移

已有 CLI、plan schema、run ID 和正常结果格式不变。正在运行的旧进程不会自动获得保护；恢复或重试时使用更新后的 runner。
旧计划仍可读取，发散 chunk 会产生额外的单结构 recovery chunk，可能增加 AP 启动次数，但不会重算已验证结果。

### 验证

- relaxation runner、config、Slurm plan/worker 定向测试 `49 passed`。
- `data/diagnostic_generation_relax_20261014/` 中 BePd2、Au2ErSi2、Co4NiSb12 和 PaO 的 generation/relaxation 小样本均
  完成；Au2ErSi2 的 4 候选从单结构 chunk 约 54.6 秒降至同进程 chunk 约 37.8 秒。小样本未复现小时级长尾，历史 ReO3/U2Mo
  日志仍是发散根因的主要证据。

## 2026-09-28：datasets 低风险去重与流程收敛

### 变更

- `datasets.mp` 新增共享的 MP 结构索引和确定性选择；benchmark、标准 dataset reference 和旧下载脚本不再各自实现
  material ID 优先、formula 最低 hull energy 回退。
- 旧下载脚本改用正式模块的 CSV 原子读写与 formula 规范化，保留原函数、CLI、返回字典和
  `<formula>__<material_id>.cif` 文件名。
- 删除只调用一次且没有独立策略的 `chunked()`、`_query_mp_for_rows()` 和 `iter_mp_structure_records()`；复用现有能量、
  reference 缺失值和相对路径 helper。
- reference 与 builder 不再提前创建输出目录；reference 解析失败时不留下空 dataset 目录，并避免已有 `system_id` 时仍计算默认值。

### 兼容性与风险

- 未删除文件，包级公开 API、CLI 参数、CSV schema、CIF 命名和正常成功路径不变。
- 同一 material ID 若 MP 异常返回多条有效结构，现在与 formula fallback 一样稳定选择最低 hull energy；通常 MP ID 唯一，
  因而仅使异常返回更确定。
- 旧脚本仍有直接调用者和独立输出契约，暂不删除；未来移除前需先迁移 README 与外部调用。

### 验证

- datasets、benchmark、旧下载脚本和顶层 CLI 定向测试 `32 passed`，完整单元测试 `136 passed`；新增失败不创建空输出目录的断言。

## 2026-09-28：generation 外围 backend 解耦

### 变更

- `cryox generate` 将 AIRSS 参数单独分组，并只向所选 backend 传递对应选项；统一 factory 负责 AIRSS 参数校验和类型转换。
- `cryox slurm plan` 新增 `--generation-backend`，新 plan 在 identity 中保存 `generation_config`；原有 `--backend`
  继续表示 relaxation backend。
- generation worker 从 plan 读取 backend/options 后调用统一 factory，不再固定选择 AIRSS；缺少 `generation_config` 的旧
  Schema 2 plan 自动按原有 `seed_cell + airss` 解释。
- CLI、worker 和 status 的通用候选计数不再要求 AIRSS 的 `<formula>-` 文件名前缀；AIRSS 内部生成前后统计仍保留该规则。

### 兼容性

- `cryox generate` 的命令形式、默认 AIRSS backend、`--seed-cell`、`--ap-executable` 和输出目录布局不变。
- plan Schema 版本、顶层 `seed_cell`、submission、staging、retry 和原子发布行为不变；新增 generation 配置参与新 plan ID。
- 当前仍只有 AIRSS 实现；新增 backend 时只需扩展统一 factory 和两个 CLI 的专属参数组装，不需要再修改 worker。

### 验证

- generation 与 Slurm plan/worker/status/CLI 定向测试 `35 passed`；完整单元测试 `138 passed`。

## 2026-10-29：本机 L1_1000 弛豫脚本

- 新增 `scripts/relax_L1_1000_local.sh`，自动收集候选库中的化学式，通过 `cryox relax` 在本机最多并行
  20 个化学式，使用 Symmetrix、FIRE、每进程 1 个 OpenMP/MKL 线程；支持传入 `--retry-incomplete`。
- 仅新增便捷入口，已有 CLI、预设和输出目录不变；验证 Bash 语法及使用 fake cryox 的参数传递，未启动实际弛豫。

## 2026-10-30：本机 L3_1000 弛豫脚本

- 新增 `scripts/relax_L3_1000_local.sh`，沿用 L1 的 Symmetrix/FIRE、20 个 formula 并发、OMP/MKL 各 1 线程、
  `process_chunk_size=1`，候选库改为 `data/csp_csv/L3_1000`，默认启用 `--retry-incomplete` 续算缺失候选。
- 保留 L1 脚本及已有 CLI 行为；已记录失败的候选不自动重试。命令行同名计算参数仍可覆盖脚本值。
- 验证 Bash 语法和 fake cryox 参数传递：收集当前 45 个 formula，默认并发 20、覆盖并发 4 均通过；未启动真实计算。

## 2026-10-30：AIRSSpy 模型缓存命中跳过转换依赖导入

- 新增 `patches/airsspy/0001-lazy-symmetrix-cache-import.patch` 及说明，基于现用 AIRSSpy 0.1.4 的
  `332414d` 提交，仅将 `jf/ml_runners.py::_symmetrix_model_file()` 中转换模块的导入移入缓存缺失分支。
- 从隔离源码离线构建并安装修复 wheel；原始 wheel、安装指纹、测试和前后对照存于
  `reports/benchmarks/airsspy-cache-hit-20261030/`。现用包 42 个文件中仅该模块改变，其他依赖版本一致。
- 缓存键、转换结果、CLI、计算参数和 run/plan ID 规则沿用原行为；缓存缺失仍正常转换。
  未调整线程策略或进程 chunk；未来重装 AIRSSpy 时需保留本补丁或采用含修复的上游版本。
- 验证：缓存及原有 ML runner 测试 41 项、安装包缓存测试 7 项、项目 relaxation runner/CLI 回归 41 项通过；
  同一 40 原子结构前后三次复测
  的 `.res` 文件逐字节一致，总耗时中位数从 13.34 秒降至 9.33 秒，峰值 RSS 从 1318 MiB 降至 657 MiB。
- 同日同步至用户自改 AIRSSpy 源码 `/home/taokuijun/airsspy`，新增缓存测试及性能说明；原有工作树修改保留。
  本地源码 41 项缓存/ML runner 测试通过，新进程缓存命中不加载转换依赖；未重装整份自改包。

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

## 2026-11-09：generation 单份初始候选

- records.py、workflow.py：公开初始结构仅 generation；移除 original_path/original_sha256 双写、校验和重放副本复用，保留原发布事务与锁。
- run/candidate SCHEMA 升至3，拒绝旧版本；无旧任务兼容或迁移。已有历史数据完全不改。
- analyze_csp.py、report_csp_analysis.py：新版本单输入校验，移除 original_files 和双目录模板说明；匹配/选择算法不变。
- 更新记录、布局、TCSP、分析fixture及回归测试，取消旧双副本兼容测试；README、AGENTS和架构说明同步。
- 兼容影响：新版不再支持旧 run 的执行/分析；新任务使用新的控制和输出目录。AIRSS 内部 orig、TCSP 冻结库与新任务恢复保留。

本项验证：主回归162通过，执行/CLI/进度补充77通过；最终布局17、记录11、TCSP纯生成重放1通过（分组重叠）。验证使用临时目录及fake AP，日志见 reports/fixes/generation-single-source-20261109；未运行真实后端弛豫。

## 2026-11-09：修复Symmetrix CPU配置实际选中CUDA

- relaxation/config.py：Symmetrix子进程明确设置SYMMETRIX_BACKEND=cpu，配置优先于父环境；不修改全局环境，其他preset不变。
- ap.py、cli.py、README：记录请求后端并明确设备支持范围；保留无优化证据保护，不将finalize提示单独判为失败。
- 测试：父环境auto/CUDA覆盖、环境隔离、正常结果伴随finalize提示、AP日志与生成/恢复回归。
- 兼容影响：新执行不再由Symmetrix自动选择GPU；不修改历史配置或自动resume旧任务。无schema、停止规则或科学算法变更。
- AIRSSpy日志依赖补丁0.1.4+cryoxlog20261109已独立构建，修复日志阈值和优化异常堆栈；安装状态及验证见reports/fixes/symmetrix-cpu-runtime-20261109，不覆盖历史wheel。

本项验证：116项回归通过，AIRSS/TCSP真实单候选短步数全流程与重复恢复均通过；AIRSSpy日志wheel作为可选附件保留，不安装。现有AIRSSpy环境未改变。

## 2026-11-09：Symmetrix支持device配置选择CPU/CUDA

- relaxation/config.py：Symmetrix允许cpu/cuda，CUDA采用已安装Symmetrix选择API并验证类型，具体selector通过子进程环境传递；拒绝CPU回退和Symmetrix cuda:N。
- execution.py、ap.py：纯生成/准备不探测弛豫GPU；uses_cuda扩展到Symmetrix，复用现有本地workers=1和Slurm gres限制，无新增调度分支。
- cli.py、README、架构说明同步；取代同日固定CPU策略，不安装AIRSSpy日志wheel，不修改历史任务或schema。
- 兼容性：默认CPU行为保持；新建Symmetrix CUDA任务需要可见且匹配的GPU插件及可用CUDA运行库，参数传递不自动修复运行库缺陷。

本项验证：配置/执行/Slurm/Workflow等83项通过，最终配置与TCSP生成恢复71项通过（分组重叠）；GPU可见选择cuda13-sm89，无GPU拒绝CPU回退，未运行GPU模型计算。日志见reports/fixes/symmetrix-device-routing-20261109。

## 2026-11-11：CryoXplorer开发根及启动脚本

- 新工作副本/home/taokuijun/cryoxplorer保留Git历史和未提交代码；Python分发、包、worker入口与CLI名称不变。
- scripts/run_local.sh、relax_L5_1000_local.sh、relax_L8_1000_local.sh按脚本位置求项目根；L5/L8历史输入只读，新输出和控制记录位于新工作根。
- 配置文档、README、AGENTS范围同步；独立分析报错文字去除目录名硬编码。科学模块、schema、哈希与资源规则不变。
- 兼容影响：日常editable安装需要切换到新根，历史实验/JSON/报告原样保留，不自动恢复旧任务。GitHub结果与测试见reports/fixes/project-rename-cryoxplorer-20261111。

- 隔离wheel验收发现AIRSS包内seed未打包，pyproject的cryoxplorer.config数据声明增加*.cell；不改seed内容或算法。

本项验收：修改前149项基线通过，新根完整单测364项与新增脚本5项通过；隔离安装及实际安装后13模块/CLI/匹配检查通过，AIRSS/TCSP真实单候选短步数流程和重复恢复通过。仅本项目editable切换到新根，其他依赖不变。GitHub因访问/接口限制未改名，origin暂留原URL；详见交付报告。

## 2026-11-24 · 模型生成配置与来源核查

- 新建 MatterGen 和 CrystalFlow 任务在有效配置中记录 `source_commit` 和 `source_changes`，用于区分固定提交和实际源码工作树。模型文件仍按已有摘要追溯。
- 空白或结构无效的模型配置会在准备阶段给出明确错误。旧 run 若冻结了修改前的 Adapter 资源摘要，使用原版本恢复。
- 验证和加载兼容性见 [代码审查修复报告](../testing/code-review-fixes-20261124.md)。
