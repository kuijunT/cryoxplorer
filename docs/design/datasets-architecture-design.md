# Datasets Input Data Layer 设计方案

> 状态：第一阶段已实施；后续扩展仍按本文档约束推进
> 日期：2026-09-24  
> 依据：`datasets_architecture_prompt.md` 及当前 `src/cryoxplorer/` 实现  
> 原则：以最小代码改动建立清晰的数据边界，不改动生成、弛豫和结构匹配算法。

## 1. 当前项目架构分析

项目只有一个安装入口：

```text
pyproject.toml
  cryox = cryoxplorer.cli:main
```

`src/cryoxplorer/cli.py` 使用 `COMMANDS` 字典和 `parse_known_args()` 将剩余参数转交各模块 CLI。当前公开命令为：

```text
cryox benchmark
cryox generate
cryox relax
cryox select
cryox match
cryox slurm
```

当前主要模块及职责如下：

| 模块 | 当前职责 | 当前状态 |
| --- | --- | --- |
| `datasets` | MP/CSV 获取、结构分析、难度分级、benchmark 导出 | 已实现，但尚不是完整输入数据层 |
| `generation` | 为单个 formula 生成 AIRSS 候选结构 | 已实现 |
| `relaxation` | 通过 AP 调用 torch-sim、ASE、Symmetrix 并管理结果 | 已实现 |
| `evaluation` | 每原子焓筛选、StructureMatcher 匹配、结果 CSV | 已实现 |
| `slurm` | 计划、任务展开、提交、状态和重试 | 已实现 |
| `validation` | 预留的验证模块 | 当前为空 |
| `reporting` | 预留的报告模块 | 当前为空，报告写入仍在 evaluation |

### 1.1 当前 datasets 函数级调用关系

```text
cryox benchmark
  -> cryoxplorer.cli.main()
  -> datasets.cli.main()
       -> parse_args()
       -> validate_args()
       -> datasets.mp（MP 查询和文档归一化）
       -> fetch_from_mp() 或 read_from_csv()
       -> build_benchmark()
            -> analyze_structures()
            -> select_structures()
            -> export_benchmark()
```

- `fetch_from_mp()` 先枚举 MP 中未弃用的 `material_id`，再分批请求结构，返回包含
  `source/material_id/formula/structure` 的 DataFrame。
- `read_from_csv()` 仅接受含 `material_id` 或 formula 类字段的元数据 CSV，并通过 `MP_API_KEY` 查询缺失结构；不再接受
  `formula+cif_string` 内嵌结构 CSV。
- benchmark 在复杂度分析前按 reduced formula 去重；同一 formula 的多个 MP 候选优先保留
  `energy_above_hull` 最低的结构，因此每个输出 CSV 中每个 formula 只有一个参考结构。
- 当一行包含有效 `material_id` 时，benchmark 优先精确查询；只有没有有效 MP ID 时才按 formula 查询。
- `analyze_structures()` 过滤无序或无法进行空间群分析的结构，计算结构复杂度。
- `select_structures()` 按复杂度百分位划分 L1-L8 并进行确定性抽样。
- `export_benchmark()` 写入分级 CSV 和 reference CIF。
- 未指定 `--levels` 时，CLI 走 `build_balanced_levels()`：复用同一套结构分析，将全部有效结构按 `complexity_score`
  升序尽可能平均分为 `L1/L3/L5/L8` 四组；该默认路径同时适用于 MP 和 CSV 输入。显式指定 `--levels` 时仍使用
  `build_benchmark()` 的原有 L1-L8 百分位分级与 `--per-level` 抽样逻辑。

通用的 MP 超时默认值、查询调用、material ID/能量归一化集中在 `mp.py`；CSV、结构转换、安全文件名和 schema 校验
集中在 `schema.py`。`benchmark.py` 与 `reference.py` 复用这些基础能力，不再互相承担工具模块职责。

### 1.2 当前 matching 函数级调用关系

```text
cryox match
  -> evaluation.matching_cli.main()
  -> match_benchmark_csv()
       -> 逐行读取 formula/reference_cif
       -> match_lowest_energy_structures()
            -> select_lowest_energy_structures()
            -> match_ranked_structures()
                 -> load_structure()
                 -> StructureMatcher
  -> save_matched_structures()
  -> write_match_csv()
  -> write_match_split_csv()
```

matching 当前硬性要求 `formula` 和 `reference_cif` 两列；额外列会被忽略。相对 reference 路径按照输入 CSV
所在目录解析。空 reference 会形成失败记录，缺少 `reference_cif` 表头则整体报错。matching 当前不会访问 MP。

### 1.3 当前 Slurm 对 dataset 的依赖

```text
cryox slurm plan
  -> slurm.cli.main()
  -> create_plan()
       -> _source_record()
       -> _read_tasks()
            -> _normalize_formula()
       -> 写 plan.json/tasks.tsv/relaxation-tasks-*.tsv
```

Slurm 只强制读取 `formula`，可选保留 `system_id/difficulty/material_id/reference_cif`。它按规范化后的 formula
合并生成任务，不读取 CIF，也不访问 MP。源 CSV 的完整 SHA256 进入 `plan_id`；标准 dataset 内容变化会产生新计划，
这是预期的可复现性行为。

## 2. 当前数据流分析

当前存在两条没有完全统一的数据准备路径。

### 2.1 Benchmark 构建路径

```text
Materials Project 或含 material_id/formula 的元数据 CSV
  -> datasets.fetch_from_mp()/read_from_csv()
  -> 结构复杂度分析
  -> L1-L8 分级和抽样
  -> data/benchmark/<dataset>/csv/<level>.csv
  -> data/benchmark/<dataset>/references/<level>/*.cif
```

### 2.2 外部 reference 补全路径

```text
已有 formula/material_id CSV
  -> scripts/download_mp_references.py
  -> MP 精确 ID 查询或 formula 查询
  -> 可选写 CIF
  -> 回填 reference_cif
  -> matching
```

第二条路径位于 `scripts/`，不是安装包 API，也未进入统一 CLI。结果是数据获取、路径规则和错误处理没有统一由
datasets 管理。

### 2.3 下游主流程

```text
benchmark CSV
  -> Slurm 按 formula 固化任务
  -> generation/<candidate>.cell
  -> relax/<backend>/<run_id>/<candidate>.res
  -> evaluation 按每原子焓选择 Top-N
  -> reference_cif + Top-N RES 执行 StructureMatcher
  -> 总报告 + success.csv + fail.csv
```

目标架构应将前两条数据准备路径统一为一个 Input Data Layer，使下游只接收已规范化、已验证的 dataset。

## 3. datasets 当前功能分析

### 3.1 已有并应保留的能力

- MP Summary API 访问和批量请求；
- `material_id`、Pymatgen `Structure` 的规范化；
- material_id/formula 元数据 CSV 解析、MP 结构补全和组成一致性检查；
- 有序结构、空间群和复杂度分析；
- L1-L8 分级及确定性抽样；
- CIF 写入及同名异内容保护；
- benchmark CSV 和 reference 目录导出。

现有 `benchmark.py` 已形成稳定的分级 benchmark 工作流，本次只扩展元数据 CSV 入口和输出字段，不改变复杂度计算、分级或抽样算法。

### 3.2 当前不符合 Input Data Layer 定位的部分

- 简单 formula CSV 不能直接构建标准 dataset；
- 用户提供的 `ref_{formula}.cif` 目录不能自动绑定；
- 定向 MP reference 获取仍在 `scripts/`；
- CSV schema、空值和 reference 路径规则分散在 datasets、matching、Slurm 和脚本中；
- 没有完整 dataset 的最终验证入口；
- `formula` 在 Slurm 中规范化，而 matching 直接使用原文本，可能定位到不同目录；
- benchmark 导出的相对 `reference_cif` 可能是相对当前工作目录，而 matching 按 CSV 目录解释，存在路径重复风险；
- 当前标准输出没有 prompt 要求的 `composition/structure/metadata` 字段。

### 3.3 datasets 的目标边界

datasets 定义为整个项目的 Input Data Layer，负责：

1. Data Acquisition：读取 CSV、用户 CIF 和 MP 数据；
2. Data Standardization：统一 formula、material ID、结构和 JSON 序列化；
3. Data Enrichment：补齐组成、结构、reference CIF 和来源元数据；
4. Data Validation：验证字段、CIF、组成、路径和行身份；
5. Data Organization：发布确定的 `dataset.csv + references/`。

datasets 不负责：

- 结构生成；
- 能量或力计算；
- 结构弛豫；
- Top-N 能量筛选；
- StructureMatcher；
- Slurm 提交或重试；
- 匹配报告。

## 4. `download_mp_references.py` 分析

### 4.1 当前输入和输出

输入：

- 含 `formula` 的 CSV；
- 可选 `material_id`；
- `MP_API_KEY`；
- 可选 CIF 输出目录、CSV 输出路径和 missing CSV。

输出：

- `formula__material_id.cif`；
- 增加 `reference_cif` 的 CSV；
- 可选 missing CSV；
- `dict[formula, Path]` 返回值。

### 4.2 当前查询和选择流程

```text
读取 CSV
  -> 规范化 formula
  -> material_id 为 mp-* 时精确查询
  -> 否则按 formula 查询
  -> 过滤无效或无序结构
  -> formula fallback 按 (energy_above_hull, material_id) 取最小值
  -> CifWriter 写 CIF
  -> 回填 reference_cif
```

### 4.3 可迁移逻辑

- 精确 material ID 优先于 formula fallback；
- MP document 同时兼容对象和字典；
- `(energy_above_hull, material_id)` 稳定排序；
- 只接受可解析且有序的结构；
- CIF 文本稳定换行；
- 同名同内容复用、同名异内容拒绝覆盖；
- formula 无效、ID 组成不一致、MP 无结构等失败原因。

### 4.4 必须修正的问题

- 当前用 formula 作为字典键，同 formula 不同 material ID 会冲突，无法支持多晶型；
- 已有有效 `reference_cif` 仍可能重复查询；
- 在判断是否需要查询前就要求 API key，无法离线复用完整 dataset；
- `output_dir=None` 时即使查询成功也不保存 CIF，最终仍可能写成“无”；
- CSV 原地写入不是原子替换；
- missing 记录没有源行号或 `system_id`；
- MP 网络/鉴权错误与“单个 formula 不存在”没有明确分层；
- 不支持用户 reference 目录、composition、structure 和 metadata。

脚本业务逻辑已迁入正式 datasets 模块，不能让包内代码反向 import `scripts`。为保证既有调用不受影响，
当前 `scripts/download_mp_references.py` 暂保留为兼容入口；新代码和新文档应优先使用 `cryox getref` 或
`get_mp_references_structure()`。待外部调用方迁移后，再单独移除该脚本。

## 5. 当前实现与目标差异

| 功能 | 当前实现 | 目标需求 | 缺失/风险 | 最小改动建议 |
| --- | --- | --- | --- | --- |
| MP 查询 | benchmark 全库查询；脚本定向查询 | formula/ID 定向补全和直接 MP 构建 | 两套实现分散 | 全库工作流留在 benchmark；共享定向查询迁入 `mp.py` |
| dataset 生成 | 输出分级 CSV | 简单 CSV 或 MP 生成标准 `dataset.csv` | formula-only 不支持 | 新增薄 `builder.py`，复用现有解析和 MP 逻辑 |
| reference CIF 管理 | benchmark 写 CIF；脚本可选写 CIF | 用户 CIF 优先，缺失时 MP 补齐 | 无目录扫描和统一命名 | 在 `reference.py` 集中处理 |
| CIF 匹配 | matching 读取 CSV 路径 | datasets 按 formula/ID 绑定 CIF | 输入层绑定缺失 | builder 发布前完成绑定，matching 不变 |
| 数据验证 | 各模块局部验证 | dataset 发布前完整验证 | schema/路径/组成规则分散 | 新增轻量 `schema.py` |
| 缓存机制 | 仅同名 CIF 幂等，仍重复请求 | 避免重复 MP 查询 | 无查询级复用 | 首期复用落盘 CIF并在单次调用内去重 |
| 错误处理 | 部分跳过、部分报错 | 区分行缺失和系统故障 | 网络失败可能混入缺失 | builder 汇总行问题；网络/鉴权整体失败 |
| 多候选结构 | formula fallback 选最低 hull | 选择策略确定且可审计 | 多晶型被 formula 键合并 | 按行/system_id 处理并记录选择元数据 |
| 路径语义 | 可能写 cwd-relative 路径 | matching 可移植解析 | 相对基准不一致 | 一律相对 `dataset.csv` 写入 |

## 6. datasets 重新设计方案

为减少改动，不采用六个“一文件一个薄函数”的模块，也不引入 Pydantic、ORM、数据库或 provider/plugin 框架。
目标结构保持少量高内聚模块；定向 MP 查询同时被 benchmark 和 reference 使用后，独立为一个共享模块：

```text
src/cryoxplorer/datasets/
├── __init__.py          # 公共 API
├── benchmark.py         # 保留现有分级、抽样和 benchmark 导出
├── cli.py               # 保留现有 cryox benchmark
├── mp.py                # MP 默认配置、定向查询和返回文档归一化
├── schema.py            # schema、CSV I/O、规范化、路径和最终验证
├── reference.py         # 用户 CIF + 定向 MP 查询 + CIF 发布
├── builder.py           # 标准 dataset 工作流编排
└── dataset_cli.py       # cryox dataset build 与薄 cryox getref 入口
```

### 6.1 `mp.py`

只承载两个工作流确实共享的 MP 基础能力：timeout 默认值、material ID/formula 定向查询、MP 文档字段读取以及
material ID/能量/结构归一化。全库枚举、批次失败后继续等 benchmark 特有策略仍保留在 `benchmark.py`。

### 6.2 `schema.py`

合并 prompt 示例中的 `schema.py + loader.py + validator.py`，避免三层薄包装。职责：

- 标准字段常量和缺失值规则；
- formula 规范化；
- 输入 CSV 读取并保留未知字段；
- `composition/structure/metadata` 的确定性 JSON 编解码；
- `reference_cif` 相对路径解析；
- dataset 行和整体约束验证；
- 原子写入 `dataset.csv`。

### 6.3 `reference.py`

合并 prompt 示例中的 `mp_client.py + reference.py`。职责：

- 扫描用户 reference 目录；
- 校验文件名、CIF 内容和 formula 是否一致；
- 批量查询 material ID 和 formula；
- 稳定选择 MP 候选；
- 将结构写入标准 reference 目录；
- 返回补全后的逐行记录和诊断信息；
- 提供已约定的 `get_mp_references_structure()` API。

MP 客户端共享部分由 `mp.py` 提供；reference 保留逐行选择、问题汇总和 CIF 发布，不把这些工作流策略下沉到客户端层。

### 6.4 `builder.py`

只负责编排，不实现 MP 细节或 CIF 解析：

```text
load input
  -> normalize rows
  -> prepare reference CIFs
  -> enrich structure fields
  -> validate complete dataset
  -> atomically publish dataset.csv
```

### 6.5 `dataset_cli.py`

只负责参数解析、读取 `MP_API_KEY`、调用 `build_dataset()`、打印结果和转换退出码。

### 6.6 保留 `benchmark.py`

现有复杂度分析、L1-L8 分级和抽样逻辑保持不变。benchmark 导出仅统一为目标列，并将参考 CIF 命名为
`ref_{formula}.cif`：

- 输出共享的标准列；
- 将 reference 路径改为相对 CSV 的路径；
- 分级 CSV 输出 `source/material_id/formula/reference_cif/difficulty/complexity_score/n_atoms/n_elements/`
  `n_inequivalent_sites/crystal_system`；标准 `dataset.csv` 仍由 `builder.py` 负责生成。

## 7. 模块结构和调用关系

```text
cryox dataset build
  -> datasets.dataset_cli.main()
  -> datasets.builder.build_dataset()
       -> datasets.schema.load_input_rows()
       -> datasets.schema.normalize_formula()
       -> datasets.reference.prepare_reference_cifs()
            -> 复用已有 reference_cif
            -> 扫描用户 reference-dir
            -> datasets.mp.query_mp_documents()（仅未解决行）
       -> datasets.schema.validate_dataset()
       -> datasets.schema.write_dataset_csv()

cryox benchmark
  -> 现有 datasets.cli.main()
  -> 未指定 levels 时 build_balanced_levels()；否则 build_benchmark()
  -> formula/material_id 定向查询复用 datasets.mp
  -> 读取 MP 全量数据或按 material_id/formula 补全元数据 CSV
  -> 保持复杂度分析和分级逻辑
  -> 输出标准分级 CSV 和 ref_{formula}.cif

cryox match
  -> 现有 match_benchmark_csv()
  -> 只读取标准 dataset.csv
  -> 不导入 mp_api、不查询 MP、不生成 reference CIF

cryox getref
  -> datasets.dataset_cli.getref_main()
  -> datasets.reference.get_mp_references_structure()
  -> 与 builder 共用同一 MP 行解析和 CIF 写入引擎
```

依赖方向为：

```text
datasets -> 标准 dataset 文件 <- generation/slurm/evaluation
```

模块通过文件契约连接；matching 不反向承担 datasets 职责。

## 8. 数据流程设计

### 8.1 formula CSV + 用户 CIF

```text
formula CSV
  -> 规范化 formula
  -> 扫描 --reference-dir
       -> 优先 ref_<formula>__<material_id>.cif
       -> 其次 ref_<formula>.cif
  -> 解析 CIF 并校验组成
  -> 补充 composition/structure/metadata
  -> 完整性验证
  -> DATASET_DIR/dataset.csv
  -> DATASET_DIR/references/*.cif
```

用户 CIF 会复制到 dataset 的 `references/`，原始文件不修改。显式提供但损坏或组成不一致的 CIF 必须报错，不能静默
改用 MP 掩盖输入问题。

### 8.2 formula CSV + MP 补全

```text
formula CSV
  -> 已有 reference_cif 优先
  -> 用户 CIF 其次
  -> material_id 精确 MP 查询
  -> formula fallback 查询
  -> 稳定选择一个候选
  -> 写 CIF、结构 JSON、metadata
  -> 完整性验证
  -> 原子发布 dataset.csv
```

### 8.3 直接从 MP 构建

第一阶段保留并复用当前 `cryox benchmark --source mp`，避免再实现一套全库抽样。其导出补齐标准 schema 和合并
`dataset.csv`。第二阶段如确实需要“不分难度的随机 dataset”，再为 `cryox dataset build --from-mp --count N --seed N`
增加确定性抽样；不能把排序后的前 N 个材料称作随机抽样。

### 8.4 标准输出布局

```text
DATASET_DIR/
├── dataset.csv
└── references/
    ├── ref_Li3PS4__mp-123.cif
    └── ref_Li7La3Zr2O12__mp-456.cif
```

`reference_cif` 写为相对 `dataset.csv` 的路径：

```text
references/ref_Li3PS4__mp-123.cif
```

这与 matching 当前的相对路径解析规则一致，也能在移动整个 dataset 目录后继续工作。

`cryox benchmark` 的分级 CSV 采用独立的 level reference 目录，并按用户可见的 formula 命名为
`ref_{formula}.cif`；标准 dataset builder 仍允许 material ID 后缀，以区分同 formula 的多晶型。

### 8.5 标准 CSV schema

必需列：

| 字段 | 格式 | 约束 |
| --- | --- | --- |
| `system_id` | string | 行级稳定唯一标识；不能只使用 formula |
| `source` | string | `Materials Project`、`user-cif` 等 |
| `formula` | string | Pymatgen 规范化后的目录安全 formula |
| `material_id` | string | MP 来源必须填写；用户 CIF 可为空 |
| `composition` | compact JSON | 元素到计量数的映射 |
| `structure` | compact JSON | `Structure.as_dict()` 的确定性 JSON |
| `reference_cif` | path string | 相对 dataset CSV，文件必须存在且可解析 |
| `metadata` | compact JSON | 查询、选择和来源元数据 |

现有字段 `difficulty/complexity_score/n_atoms/n_elements/n_inequivalent_sites/crystal_system` 继续保留为可选列。

`structure` 与 CIF 存在数据重复，但这是当前 prompt 明确要求的 schema。matching 仍以 `reference_cif` 为权威结构输入。
如果后续确认 CSV 体积优先，可单独讨论将 `structure` 改为可选字段，不能在实现时自行省略。

## 9. CLI 设计

### 9.1 标准构建命令

```bash
cryox dataset build formulas.csv \
  --output-dir data/datasets/my_dataset \
  --reference-dir references \
  --from-mp
```

参数：

| 参数 | 作用 |
| --- | --- |
| `INPUT.csv` | 可只包含 formula；第一阶段必填 |
| `--output-dir` | 标准 dataset 输出目录，建议必填 |
| `--reference-dir` | 可选用户 CIF 目录 |
| `--from-mp` | 允许使用 MP 补全本地无法解析的行 |
| `--timeout` | MP 超时，默认 180 秒 |
| `--overwrite` | 仅允许显式覆盖不同的既有输出 |

`--reference-dir` 和 `--from-mp` 可以同时使用，解析顺序固定为“本地优先、MP 补缺”。没有 `--from-mp` 时不允许
隐式联网；本地 reference 不完整则构建失败。

### 9.2 与现有命令的关系

- 保留 `cryox benchmark`，避免重写已稳定的分级 benchmark 工作流；
- `--source csv` 仅接受含 `material_id`/formula 的元数据 CSV，并通过 `MP_API_KEY` 补齐结构后进入同一分析流程；
  不再兼容 `formula,cif_string` 内嵌结构 CSV；
- 保留 `cryox match` 名称和参数；
- 不在 `cryox match` 中加入默认联网行为或 `--auto-get-mpstructure`；
- 按此前约定增加 `cryox getref`，但它只是同一 reference API 的薄快捷入口，不能保留第二套 MP/CSV 实现。

`getref` 保持紧凑参数面：

```bash
cryox getref --csv formulas.csv
cryox getref --csv formulas.csv --output-dir data/datasets/my_dataset/references
```

未指定 `--output-dir` 时使用输入 CSV 所在目录；命令原子回填输入 CSV 的 `reference_cif`。完整、严格且不修改输入的
新工作流仍以 `cryox dataset build` 为主。

### 9.3 API key

CLI 只从环境读取：

```bash
export MP_API_KEY="<key>"
```

只有确实存在待查询行且启用了 `--from-mp` 时才检查 key。完全由已有 CIF 构建时不需要 MP 环境。

## 10. Python API 设计

### 10.1 工作流入口

```python
def build_dataset(
    input_csv: str | Path,
    output_dir: str | Path,
    *,
    reference_dir: str | Path | None = None,
    from_mp: bool = False,
    api_key: str | None = None,
    timeout: int = 180,
    overwrite: bool = False,
) -> Path:
    """Build and validate a standard dataset, returning dataset.csv."""
```

职责：编排完整流程并返回最终 `dataset.csv`，不暴露中间 DataFrame 作为持久契约。

### 10.2 MP reference API

```python
def get_mp_references_structure(
    input_csv: str | Path,
    output_dir: str | Path | None = None,
    *,
    output_csv: str | Path | None = None,
    missing_csv: str | Path | None = None,
    api_key: str | None = None,
    timeout: int = 180,
) -> Path:
    """Resolve missing MP references and return the enriched CSV path."""
```

这是此前约定的公共文件级 API。`output_dir=None` 时使用输入 CSV 所在目录，`output_csv=None` 时原子更新输入 CSV。
函数按行或 `system_id` 处理，不能返回 `dict[formula, Path]`。`builder.py` 通过 `reference.py` 内部的逐行解析引擎复用
相同查询逻辑，避免为了适配文件 API 而重复读写中间 CSV。

### 10.3 Reference 准备

```python
def prepare_reference_cifs(
    rows: list[dict[str, str]],
    output_dir: str | Path,
    *,
    reference_dir: str | Path | None = None,
    from_mp: bool = False,
    api_key: str | None = None,
    timeout: int = 180,
) -> list[dict[str, str]]:
    """Reuse, copy, download, serialize, and attach reference structures."""
```

### 10.4 Schema API

```python
def load_dataset(path: str | Path) -> list[dict[str, str]]:
    """Read CSV rows without discarding unknown columns."""


def validate_dataset(rows: list[dict[str, str]], csv_parent: Path) -> None:
    """Reject incomplete or internally inconsistent standard datasets."""
```

公共 API 初期只导出 `build_dataset()`、`get_mp_references_structure()`、`load_dataset()` 和
`validate_dataset()`；其余查询、解析和转换函数保持模块私有，避免扩大维护面。

## 11. MP 选择、缓存和异常策略

### 11.1 多候选选择

优先级：

1. 已有有效 `reference_cif`；
2. 用户提供的精确 `ref_<formula>__<material_id>.cif`；
3. 用户提供的 `ref_<formula>.cif`；
4. MP `material_id` 精确查询；
5. MP formula 查询。

formula 查询只接受有序且约化组成一致的结构，按以下键升序排序：

```text
(energy_above_hull 缺失标记, energy_above_hull, material_id)
```

默认选第一个，并在 `metadata` 中记录候选数、选中 ID、能量和选择规则。多个 formula 相同但 material ID 不同的行
必须分别处理。未来的 `all candidates` policy 暂不加入 CLI。

### 11.2 缓存

第一阶段只实现：

- 单次调用内对重复 material ID/formula 查询去重；
- 复用已存在且校验通过的 CIF；
- 相同路径同内容幂等；
- 不同内容拒绝静默覆盖。

这些文件本身就是足够的落盘缓存。暂不建设全局数据库缓存，因为 formula 查询会受到 MP 数据更新和候选选择策略变化
影响。确认存在速率瓶颈后，再增加 output-dir 内的 manifest，记录查询时间、策略和选中 material ID。

### 11.3 异常处理

| 异常 | 行为 |
| --- | --- |
| CSV 缺少 formula、formula 为空或非法 | 聚合行号后构建失败 |
| 用户 CIF 损坏或组成不一致 | 构建失败，不用 MP 静默替代 |
| MP 查不到单个 formula | 记录行级 issue；完整模式不发布 dataset.csv |
| API key 缺失 | 仅在需要 MP 时失败 |
| MP 鉴权、网络、SSL 或服务失败 | 整体失败，不能记录成“结构不存在” |
| 既有 CIF 同名但内容不同 | 无 `--overwrite` 时失败 |
| reference 缺失或不可读 | 最终验证失败 |
| JSON 字段无效 | 最终验证失败 |

查询和验证应在发布前完成，`dataset.csv` 使用同目录临时文件后原子替换。原始输入 CSV 不原地修改。

## 12. matching 接口设计

目标边界：

```text
datasets：raw input -> 完整标准 dataset
matching：dataset.csv -> 结构匹配结果
```

### 12.1 matching 是否需要修改

第一阶段不修改 `evaluation/matching.py`：

- 标准 dataset 已包含它需要的 `formula/reference_cif`；
- 额外 schema 字段会被当前实现忽略；
- Top-N、StructureMatcher、RMS、success/fail 和结构保存逻辑全部保持不变；
- evaluation 不导入 `mp_api`，也不产生网络副作用。

仅增加集成回归测试，证明标准 dataset 可以直接传给 `match_benchmark_csv()`。如未来希望 matching CLI 提前给出更完整的
schema 错误，可以只读调用 `validate_dataset()`，但这不是第一阶段必需改动。

### 12.2 兼容性

- 旧 CSV 只要仍含 `formula/reference_cif`，继续可用于 matching；
- 标准化 formula 解决 Slurm 与 matching 目录名可能不一致的问题；
- 同 formula 多 reference 继续共享候选库，并按不同 reference path 分别匹配；
- `system_id` 暂不会进入匹配结果，属于后续报告 schema 改进，不在本次最小改动范围。

此前讨论的 matching 自动获取 MP reference 与当前 Input Data Layer 边界冲突，因此不作为目标设计。需要一键工作流时，应在
更高层命令依次调用 `build_dataset()` 和 matching，而不是让 `matching.py` 自己联网。

## 13. 测试方案

### 13.1 Dataset builder

- formula-only CSV 能构建标准 dataset；
- 未知输入列被保留；
- formula 规范化与 Slurm 目录名一致；
- 缺字段、空行、非法 formula 汇总报错；
- 最终 CSV 列顺序、JSON 序列化和路径稳定；
- 写入失败不产生半成品 dataset.csv；
- 重复执行幂等。

### 13.2 MP 查询

- material ID 精确查询；
- formula fallback 选择最低 `energy_above_hull`；
- 能量相同时按 material ID 稳定选择；
- 同 formula 不同 material ID 分别处理；
- 已有 reference 时 MPRester 零调用；
- 无需查询时不要求 API key；
- MP 无结果与网络/鉴权失败区分；
- unordered、组成不一致和无效 structure 被拒绝；
- 单次重复 ID/formula 只查询一次。

### 13.3 用户 CIF

- `ref_<formula>.cif` 正确绑定；
- 精确 material ID 文件优先；
- 文件名 formula 和实际组成不一致时报错；
- 损坏 CIF 不会回退到 MP；
- 复制到标准 references 目录且不修改源文件；
- 同名同内容复用、同名异内容拒绝。

### 13.4 CLI

- `cryox --help` 显示 `dataset`；
- `cryox dataset build --help` 完整；
- 参数正确转交 `build_dataset()`；
- `--from-mp` 关闭时不联网；
- 领域错误输出到 stderr 且无 traceback；
- 现有 `cryox benchmark` 命令保持工作。

### 13.5 matching 集成

- 标准 dataset 和额外列不改变原有匹配结果；
- 相对 reference 路径可正确读取；
- 同 formula 不同 reference 分别匹配；
- matching 不调用 MP；
- Top-N、success/fail 和结构保存回归测试继续通过。

### 13.6 Slurm 回归

- 标准 dataset 可直接创建 plan；
- 同 formula 多 reference 仍只创建一个 formula 任务；
- 额外标准列不改变任务映射；
- 标准化 formula 与 generation 目录一致；
- dataset 内容变化继续产生新 `plan_id`。

所有 MP 测试使用 fake MPRester，不依赖公网。真实 MP smoke test 只在显式设置 API key 和网络环境时人工执行。

## 14. 风险分析

| 风险 | 影响 | 控制措施 |
| --- | --- | --- |
| formula-only 查询存在多晶型歧义 | 可能选择非预期 reference | 优先要求 material ID；记录稳定选择规则和候选数 |
| structure JSON 使 CSV 变大 | I/O 和 Git diff 增大 | 使用紧凑 JSON；matching 仍读取 CIF；后续可讨论改为可选 |
| MP API/SSL 不稳定 | 构建失败 | 区分系统错误与 not-found；复用 CIF；不让 matching 联网 |
| 相对路径规则变化 | 旧 CSV 可能行为不同 | 只对新导出统一规则；保留 matching 现有解析方式 |
| 同 formula 多晶型 | 文件覆盖或结果合并 | 使用 system_id/material ID 和唯一文件名，不以 formula 作行键 |
| 用户 CIF 与 MP 冲突 | 来源不明确 | 用户显式输入优先，metadata 记录 source，冲突时报错 |
| 标准 CSV 改变 Slurm 哈希 | 产生新 plan_id | 视为正确的输入快照变化，并在文档说明 |
| 一次重写 benchmark | 回归面过大 | 保留 benchmark.py，只接入共享 schema 和路径修正 |
| 过度抽象 | 代码量和维护面扩大 | 首期四个新模块，不引入框架或全局缓存 |

## 15. 最小改动实施步骤

### 阶段 1：固化数据契约

1. 新增 `datasets/schema.py`；
2. 定义标准列、formula 规范化、JSON 格式和相对路径规则；
3. 为 schema 和最终验证补充单元测试。

### 阶段 2：迁移 reference 逻辑

1. 将 `download_mp_references.py` 的查询、排序和 CIF 写入迁至 `datasets/reference.py`；
2. 改为逐行/system_id 处理；
3. 加入已有 reference 复用和用户 CIF 目录扫描；
4. 将原有 fake MP 测试迁到正式模块并补齐异常测试；
5. 为保证已有批处理可继续运行，旧脚本暂保留；外部调用迁移完成后再删除或改成纯兼容包装器。

### 阶段 3：增加标准 builder 和 CLI

1. 新增薄 `datasets/builder.py`；
2. 新增 `datasets/dataset_cli.py`；
3. 在顶层 `COMMANDS` 增加 `dataset`；
4. 在 `datasets.__init__` 导出最小公共 API；
5. 不增加新的第三方依赖。

### 阶段 4：小范围对齐现有 benchmark（后续）

1. 保持分析、分级和抽样算法不变；
2. 修正 reference 相对路径；
3. 补齐标准字段；
4. 视需要额外导出合并 `dataset.csv`，保留现有分级 CSV。

### 阶段 5：下游回归

1. matching 核心代码不改，只增加标准 dataset 集成测试；
2. Slurm 核心流程不改，验证 formula 和额外字段兼容；
3. 运行完整测试和 CLI help smoke test；
4. 更新 README、`architecture-evolution.md` 和 `module-change-history.md`。

### 阶段 6：延后功能

仅在实际需求出现后再实现：

- 不分难度的 MP 随机 dataset CLI；
- 全局 MP cache/manifest；
- all-candidates 多参考策略；
- provider/plugin 数据源框架；
- 将 loader、validator、mp_client 拆成独立模块；
- matching 输出加入 system_id 和完整输入 provenance。

## 16. 预计修改范围

第一阶段实际实现：

- 新增 5 个小模块：`mp.py/schema.py/reference.py/builder.py/dataset_cli.py`；
- 修改 `datasets/__init__.py` 和顶层 `cli.py`；
- 小范围扩展 `benchmark.py`，兼容元数据 CSV，并输出目标字段及 `ref_{formula}.cif`；
- 保持 `scripts/download_mp_references.py` 的旧输出兼容；
- 新增并扩展 datasets 测试；
- 暂不删除旧脚本，待调用方迁移后再处理兼容层；
- 不修改 generation、relaxation、StructureMatcher 和 Slurm 调度算法；
- 不新增依赖。

代码变更主要是现有逻辑迁移、逐行数据模型和验证，预计生产代码约 300-450 行净新增/迁移。若一次拆成 prompt 示例的
六个独立模块、加入全局缓存或让 matching 自动联网，改动量和耦合都会明显增加，不属于本次最小实现。

## 17. 文档落地规则

本文保存完整设计和待确认决策。只有在方案确认并实施后，才将稳定结论同步到：

- `architecture-evolution.md`：Input Data Layer 边界、数据流、schema 和目录；
- `module-change-history.md`：新增 API、CLI、默认值和兼容性影响；
- `maintenance/troubleshooting-fixes.md`：仅记录实施或运行中实际复现并验证的问题。

## 18. 低风险结构复核结论

当前八个文件的边界继续保留：`benchmark.py` 是完整的分级 benchmark 流程，`builder.py` 是标准 dataset 的单一编排入口，
`reference.py` 管理逐行 reference 决策和 CIF 发布，`mp.py` 只封装两个流程共享的 MP 查询与候选选择，`schema.py` 集中
CSV/路径/序列化/最终校验，两个 CLI 文件分别对应 benchmark 与 dataset/getref 两组命令。把这些文件进一步合并会混合
工作流策略与数据契约；把 `schema.py` 再拆成 loader/validator/writer 则只会增加文件跳转。

本轮收敛以下真实重复，不增加新文件或 service/registry 层：

- MP 文档过滤、按 material ID/formula 建索引和确定性选取统一在 `mp.py`；benchmark、reference 与旧下载脚本共享；
- 旧下载脚本复用 `schema.py` 的 CSV 读写和 formula 规范化，但保留旧函数返回值、CLI 与 CIF 命名格式；
- 删除仅调用一次的 `chunked()`、`_query_mp_for_rows()` 和 `iter_mp_structure_records()`，将简单循环放回其唯一调用流程；
- reference 只在真正发布 CIF 时创建目录，builder 由 CSV writer 创建输出目录，失败不再留下空 dataset 目录；
- `system_id` 只在输入为空时生成一次，能量归一化和 reference 缺失/路径处理复用已有 helper。

调用检索未发现可安全删除的公开 API 或其余 dead code。`scripts/download_mp_references.py` 仍被 README 和单元测试直接调用，
且具有旧文件名与返回字典契约，因此暂时不能删除或简单转发给 `get_mp_references_structure()`。
