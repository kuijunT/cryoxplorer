# P1：固定 formula Generator 解耦实施报告

日期：2026-11-17。项目：`/home/taokuijun/cryoxplorer`。
起点 Git HEAD：`9bc17e8285cad44e90951e7b562ac83b0bbe42de`，工作树原有修改已保留。
环境、初始状态及 120 个源文件/测试/文档哈希见
[初始快照](initial-environment-and-worktree.json)。本报告中的改动范围相对于任务开始时的工作树，
不是相对于 Git HEAD；因此 `git diff` 中其他既有修改不属于本次 P1。

## 1. 结果与范围

已整理为一个轻量静态 Registry、算法专属 Adapter 配置/资源入口，以及中立 CELL 导出模块。
Workflow 不再给所有 `candidates` 注入 `topn`；TCSP 自己维持有效默认值 10、显式覆盖和正整数校验。
新的固定组成 Adapter 可通过新增模块、配置及一条注册信息复用现有准备子进程、冻结、批次、提交与恢复。
测试 Fake Generator 在没有 `topn`、不修改 Workflow 算法分支的情况下走通两种候选执行模式。

没有重写 AIRSS/TCSP 科学算法，没有改变 formula 身份、组成模型、AP 命令、Records schema、
发布 intent、冻结格式、Slurm 或取消机制。未安装依赖，未运行真实模型推理、DFT、GPU 训练或 Slurm 提交。
历史结构、运行记录、配置和实验结果没有迁移或改写。

## 2. 修改前后的边界

### 修改前

```mermaid
flowchart TD
    C[CLI] --> W[Workflow prepare_run]
    W --> P[按 candidates 注入 topn=10 / 校验范围]
    W --> Y[公共 YAML 模块: AIRSS 与 TCSP 字段分支]
    W --> R[Registry: callable 表 + kind 表]
    R --> A[AIRSS seed]
    R --> T[TCSP prepare]
    R --> H[按 tcsp 名称发现资源]
    T --> X[TCSP 目录内的 Structure to CELL]
    A --> S[AP Search / build-only]
    T --> F[准备 worker / 冻结 / 现有批次]
    F --> AP[AP Relax 或 GENERATED 提交]
    S --> REC[Records]
    AP --> REC
```

### 修改后

```mermaid
flowchart TD
    C[CLI / local 或 Slurm / formula worker] --> W[同一个 Workflow 循环]
    Y[公共 YAML: 读取和形状检查] --> R[单一静态 Registry: kind + Adapter 模块]
    W --> R
    R --> A[AIRSS: 配置 / seed 准备]
    R --> T[TCSP: topn / 资源 / 有限候选准备]
    R --> N[新固定 formula Adapter]
    T --> X[共享 Structure to CELL]
    N --> X
    A --> S[原 AP Search / build-only]
    T --> F[原准备 worker / frozen checkpoint]
    N --> F
    F --> B[原批次复制 / GENERATED 或 AP Relax]
    S --> REC[原 Records: intent / hashes / terminal JSON]
    B --> REC
```

注册信息只含协议和模块路径，不扫描插件、不增加继承体系、DAG、状态机或调度器。
运行时仍区分 `seed` 与 `candidates`，而不判断候选算法名称。

## 3. 实际文件变更

| 文件 | P1 职责及原因 |
| --- | --- |
| `generation/registry.py` | `GeneratorSpec` 单表维护协议与惰性模块；统一 lookup、prepare 基本合同和资源入口，复用 `records.digest`。 |
| `config/generators.py` | 保留 YAML 读取/安全解析；向选中 Adapter 传递配置和 runtime options；旧资源路径函数保留转发入口。 |
| `generation/airss.py` | 接收 AIRSS 专属 seed 配置校验和标准 prepare 包装；原 `prepare_seed` 函数体不变。 |
| `generation/tcsp/config.py`（新增） | TCSP 路径规则、字段、默认值、`topn` 类型/范围校验集中于算法模块。 |
| `generation/tcsp/preparation.py` | 声明既有资源文件集合，保留旧哈希入口转发；科学生成与截断调用不变。 |
| `workflow.py` | 移除 candidates-wide `topn` 策略；保留 `topn` 参数作为显式值转发别名。协议来自统一注册信息；核心执行循环不变。 |
| `cli.py` | 用 `generator_kind()` 替代平行 kind 表查询；CLI 参数、目录管理、local/Slurm 执行不变。 |
| `generation/export.py`（新增） | 从 TCSP 机械移动通用 CELL 导出与往返校验。 |
| `generation/tcsp/export.py` | 保留原公开导出入口，成为共享函数别名。 |
| `progress.py` | 有限候选准备前缀使用实际生成器名称；AIRSS/TCSP 原文字和计数保持不变。 |
| `test_generator_registry.py`（新增） | 惰性导入、协议、非法返回、错误参数、资源哈希及非 TCSP 标签。 |
| `test_fake_generator.py`（新增） | 注册到真实准备子进程、冻结、纯生成/fake 弛豫、提交后中断恢复、资源变更拒绝。 |
| `tests/fixtures/generators/p1_fake_adapter.py`（新增） | 只用于测试，合法固定组成、有限候选、共享导出和资源声明，不接受 topn。 |
| `test_shared_export.py`、`tests/fixtures/generation-export/`（新增） | 改动前旧实现生成的固定输入、CELL 与 metadata 字节基准；验证新旧入口、metadata 两种模式。 |
| `test_generator_config.py` | 直接配置加载现在包含 TCSP 有效默认 topn；run 快照有效配置不变。 |
| `test_p0_contracts.py` | 保留参数透传/返回对象身份覆盖，改用描述符；将错误 topn 注入刻画替换为不注入/显式不支持时拒绝合同。 |
| `test_tcsp_export.py` | 确定性时钟/UUID monkeypatch 指向共享实现模块；原有断言不变。 |
| `docs/generator-contract.md`（新增） | Adapter 签名、输入输出、协议、资源和错误/恢复合同及接入步骤。 |
| `docs/architecture-evolution.md`、`docs/module-change-history.md`、`docs/usage.md` | 记录边界、兼容影响及接口文档链接；保留既有内容。 |

以上源码路径相对 `src/cryoxplorer`，测试路径相对 `tests/unit`，另有前缀时按完整相对路径解释。
完整文件哈希比较见 [范围验证](preservation-check.json)。本任务未修改 README、依赖声明及运行 YAML。

## 4. 接口与关键源码

详细合同见 [Generator contract](../../../docs/generator-contract.md)。核心位置：

| 入口 | 文件与行号 | 含义 |
| --- | --- | --- |
| `GeneratorSpec` / `generator_kind` | `generation/registry.py:9,24` | 单一注册源；查询 kind 不加载算法。 |
| `generator_adapter` / `prepare_generator` | `generation/registry.py:30,35` | 惰性加载与 kind、Path/非空 list 的基本合同检查；保持返回字典身份。 |
| `hash_resource_files` / `generator_assets` | `generation/registry.py:50,56` | 资源声明路由与已有 digest 复用。 |
| `load_generator_config` | `config/generators.py:12` | 公共 YAML 入口，不声明算法字段。 |
| `normalize_config` | `generation/airss.py:13`、`generation/tcsp/config.py:27` | 各算法维护字段/默认值；TCSP 拒绝 bool、非整数、非正数 topn。 |
| `resource_files` / `prepare` | `generation/tcsp/preparation.py:6,20` | 保留同一资源集合、generate→截断→CELL 返回。 |
| `prepare_run` | `workflow.py:81` | 已验证有效配置冻结；只有显式 topn 被转发，不给其他候选算法添加默认值。 |
| `export_candidates` | `generation/export.py:12` | 原 ASE CELL 实现，不启动 CASTEP。 |

`seed` 输出依旧为 `{"kind":"seed","seed":Path(...)}`，实际搜索交给 AP。
`candidates` 输出依旧为 `kind/cells` 加资源身份及可选的计数/错误信息。
准备 worker 仍验证资源覆盖、写 preparation_hash；冻结器仍校验 CELL 路径、唯一性和哈希。
算法内部 metadata 不是主流程依赖；声明的资源哈希属于必须满足的可复现性合同。

## 5. 测试过程与结果

Python：既有 `.Structure-search` 环境，3.12.9。所用依赖版本在初始快照中。
使用 `PYTHONDONTWRITEBYTECODE=1`、源码 PYTHONPATH、`--import-mode=importlib`，临时输出均在 `/tmp`。

| 阶段 | 结果 | 说明 |
| --- | --- | --- |
| 改动前受影响基线 | 30 passed，2.10 s | `test_generator_config.py test_p0_contracts.py`，实际执行。 |
| 新合同首次验证 | 1 collection error | 旧 Registry 缺少计划中的 `generator_kind`，作为先写合同的预期红灯。 |
| Registry/配置/合同整理后 | 47 passed，2.15 s | 含新增 Registry 合同；实际执行。 |
| 首次 Fake 专项 | 1 passed / 3 failed，7.55 s | 新测试故障注入绑定错误及误判资源检查发生阶段；修改测试观测点，不改业务。 |
| 较大生成专项（中间版本） | 96 passed / 2 failed，289.76 s | 新测试误以为 GENERATED JSON 含组成；另一项为 replay 错误提示措辞回归。 |
| 新合同最终专项 | 56 passed，8.95 s | Fake、Registry、配置、共享导出及 P0 合同；全部通过。 |
| replay 兼容提示修正专项 | 19 passed，3.78 s | 保留原 `does not apply` 提示合同及 Registry 回归；全部通过。 |
| P0 完整回归 | **445 passed、4 skipped、0 failed；449 项，326.09 s** | 原 P0 脚本完整执行；[日志](logs/full-pytest.log)、[JUnit](logs/full-results.xml)。 |

专项组有重叠，不可将通过数相加为独立测试总数。生成专项中间版本的两项失败已分别用真实 CELL
组成检查及恢复原错误提示解决；没有删除失败测试、放宽关键断言、增加 skip/xfail 或修改科学算法。
取消/超时没有增加等待时间来掩盖错误。

复现最终完整回归（不启用真实集成）：

```bash
cd /path/to/cryoxplorer
P0_PYTHON=/path/to/existing/environment/bin/python \
  bash reports/testing/p0-baseline-20261116/run_p0.sh
```

合同专项：

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m pytest \
  tests/unit/test_generator_registry.py tests/unit/test_fake_generator.py \
  tests/unit/test_generator_config.py tests/unit/test_shared_export.py \
  tests/unit/test_p0_contracts.py --import-mode=importlib -q \
  --basetemp=/tmp/cryox-p1-contracts -o cache_dir=/tmp/cryox-p1-cache
```

本次新增 26 项：Registry 18、共享导出 4、Fake 4；已有刻画/配置测试调整不增加数量。
P0 取消修复后历史记录为 423 项（419 passed、4 skipped、0 failed），不是本次重新运行的改动前全集。
本次改动前实际重新执行的范围为上表 30 项；最终全集与既有 P0 报告比较。

## 6. 兼容性验证清单

| 既有行为 | 本次覆盖和验证方式 |
| --- | --- |
| AIRSS seed 公式替换、AP Search、build-only | 原有 generator/workflow/CLI/AP 测试；固定假 AP，不是真实 AIRSS 搜索。 |
| TCSP 模板筛选、氧化态、排序、映射 | 原有 `test_tcsp_generation.py`；本地小型数据、stub predictor，科学代码哈希不变。 |
| topn 默认与显式优先级 | 原有运行冻结测试和新增非法输入断言；TCSP run 有效 topn 仍为 10 或显式值。 |
| 候选数量、池耗尽、截断顺序 | 原有 finite generator、replay 和 stopping 测试，新增 Fake 同一路径。 |
| CELL/metadata/命名/坐标精度 | 旧实现字节基准、往返和原有导出测试；函数 AST 去除 docstring 后完全一致。 |
| 纯生成与弛豫分离 | Fake 的真实准备子进程 + 假 AP；纯生成没有 AP 调用，弛豫只调用 relax。 |
| 冻结后恢复不重新生成 | 原有 TCSP 恢复测试与新 Fake 在提交后故障的恢复测试；生成调用次数严格为 1。 |
| 已提交候选不重算、不改写 | Fake 保留首条 JSON 字节、准备 checkpoint、run manifest 与输入哈希。 |
| current-schema 原有冻结配置 | 原有 root-only 配置/旧候选名测试不变；无需重新读取 YAML，无 schema 迁移。 |
| intent、终态提交与产物完整性 | 原有 Records、P0 合同与恢复测试；核心模块哈希不变。 |
| 本地 CPU、取消 deadline、子进程回收 | 原有 execution/cancellation 测试原样进入完整回归；代码与断言不改。 |
| Slurm 数组/资源/状态/防重 | 原有 scheduler fake/mock 测试；无真实 sbatch。 |
| Selection、Matching、Benchmark | 原有 evaluation 回归，读取显式 run 的已提交结果。 |

静态验证：未改动 `ap.py`、`records.py`、`execution.py`、Slurm、relaxation、
`generation/worker.py`、`generation/frozen.py`、TCSP `core.py`/`bertos.py` 和取消修复测试；
Workflow 主循环也未改，仅新 run 准备处调整协议查询及参数路由。

## 7. 兼容影响、限制及下一阶段边界

- 用户 CLI 命令和公开 TCSP 导出入口保持不变；直接读取规范化 TCSP 配置现在就能看到有效 topn，
  而此前是 Workflow 随后注入。run 快照字段/值与配置哈希规则保持一致。
- 内部 `GENERATORS` 值从 callable 改成 `GeneratorSpec`；直接操作该内部表的扩展/测试需使用新描述符。
  不再维护可能漂移的第二张 kind 表。
- `prepare_run(topn=...)` 为兼容调用方保留薄转发；没有在 Workflow 中保留 TCSP 默认、范围或 candidates 策略。
  未来 Adapter 的专属配置可经 YAML，不需要增加 Workflow 参数。
- 新候选准备使用现有资源身份规则。TCSP 模型/tokenizer 仍只枚举原有直接文件；没有引入递归资源策略。
  共享导出的严格字节 fixtures 对应当前 ASE 版本，将来更新写出器需显式审查字节合同。
- Fake 仅证明固定组成的 Python Adapter 边界，不代表 MatterGen/Flow Matching、GPU 资源或模型推理已接入。
- formula 仍是任务身份；generate-only 组成检查的既有限制保留。不同组成候选、无条件/属性输入属于 P2。
- 没有验证真实模型、外部 AIRSS/TCSP 大规模生成、真实 Slurm 集群或 GPU。完整回归的 skip 不算通过。
- 没有修改旧 schema 的恢复规则，没有迁移历史数据，也没有增加兼容框架。

## 8. 最终验收结论

**P1 固定 formula Generator 解耦完成，全量回归门槛通过。**
本次实际完整执行 449 项：445 通过、4 跳过、无失败/错误；相较 P0 的 419 通过增加 26 项，跳过数不变。
按模块统计见 [coverage-results.csv](coverage-results.csv)，原始日志与 XML 见 [logs](logs/)。
四项跳过分别是 native Workflow、读取 TCSP 真实基准、native AP/ASE 弛豫及本地 TCSP 模型/数据库推理；
未将这些测试记为成功。唯一 warning 来自既有错误组成回归中故意替换不存在物种的 pymatgen 提示。

完整回归已覆盖取消 deadline 与 AP 子进程清理、恢复、Records、冻结、Slurm fake 和 Evaluation。
已有用户未提交修改保持；本次没有修改执行器及其取消测试、没有重写主循环，也没有实施 P2。
可以据此继续规划 P2，但混合组成与真实新模型仍需另行建立合同和环境验收。

