# AIRSS Benchmark 程序架构

## 1. 文档目的

本文档描述 AIRSS Benchmark 的程序边界、核心模块、数据模型和扩展原则。项目目标是建立一套可复现的随机晶体结构搜索基线，使 AIRSS 随机候选能够在统一条件下通过多种计算后端弛豫，并与生成式晶体结构预测方法进行公平比较。

系统的核心原则是：

> 候选结构只生成一次，由不同后端重复使用，并由统一的评价流程分析。

对应的主数据流为：

```text
Benchmark Dataset
        |
        v
AIRSS Candidate Generator
        |
        v
Immutable Candidate Store
        |
        +----------------+----------------+
        |                |                |
        v                v                v
  torch-sim Backend   ASE Backend   Symmetrix Backend
        |                |                |
        +----------------+----------------+
                         |
                         v
              Staged Relaxation Engine
                         |
                         v
                Result/Checkpoint Store
                         |
                         v
          Deduplication and Evaluation
                         |
                         v
                Reports and Artifacts
```

## 2. 架构原则

### 2.1 生成与弛豫解耦

正式实验中的随机结构必须预先生成并持久化。后端只能读取候选库，不能在运行时重新调用 `buildcell`。这可以避免随机采样差异被误认为后端差异。

### 2.2 后端使用统一接口

torch-sim、通用 ASE calculator 和 Symmetrix 的批处理方式不同，但应向上层返回相同的数据结构。后端特有的设备、批量和线程参数应封装在适配器内部。

### 2.3 计算与评价解耦

结构匹配、去重、空间群分析和指标聚合只读取已保存的计算结果。修改匹配阈值或统计方法时，不应重新运行弛豫。

### 2.4 参数显式和完整溯源

项目不维护独立的 `configs/` 配置层。数据集信息保存在 manifest 中，生成、后端、弛豫和评价参数由 CLI 或 Python API 显式传入。每次实验保存实际生效的参数、软件版本、硬件环境和输入清单。

### 2.5 结果可恢复

每个候选结构完成一个阶段后立即写入结果。任务重复提交时，根据稳定的运行标识跳过已完成工作，并保留失败原因和重试记录。

## 3. 逻辑模块

### 3.1 数据集模块 `datasets`

负责加载、验证和标准化 benchmark 体系，不执行候选生成或弛豫。

主要职责：

- 管理化学组成和参考结构；
- 记录数据来源、版本、压力条件和许可信息；
- 记录与生成模型训练集或验证集的重叠风险；
- 区分调试体系、候选测试集和正式 benchmark；
- 验证参考结构文件、元素组成和体系 ID 的一致性。

### 3.2 候选生成模块 `generation`

封装 AIRSSpy 和 `buildcell`，将一个 `BenchmarkSystem` 转换为一组 `Candidate`。

主要职责：

- 解析或估计 `VARVOL`、`MINSEP` 和 `NFORM`；
- 设置随机种子和对称性生成条件；
- 检查晶胞、坐标、原子间距和元素计量；
- 计算规范化结构哈希；
- 保存原始 `.cell`、`.res` 或 extxyz 文件；
- 记录 AIRSS、AIRSSpy 和 `buildcell` 版本。

候选生成接口建议为：

```python
class CandidateGenerator(Protocol):
    def generate(
        self,
        system: BenchmarkSystem,
        parameters: GenerationParameters,
    ) -> Iterable[Candidate]:
        ...
```

### 3.3 存储模块 `store`

初期采用“结构文件 + Parquet/SQLite 索引”的方式：结构文件便于使用 ASE 和 Pymatgen 读取，结构化索引用于查询状态、聚合指标和断点续算。

存储层必须保证：

- 原始候选结构不可变；
- 写入结果时使用临时文件和原子替换；
- 同一运行标识不会产生含义冲突的重复记录；
- 轨迹、最终结构、日志和性能数据能够通过 ID 关联；
- Schema 变化时具有明确版本号。

### 3.4 后端适配模块 `backends`

三个后端实现统一的弛豫接口：

```python
class RelaxationBackend(Protocol):
    name: str

    def initialize(self, parameters: BackendParameters) -> None:
        ...

    def single_point(
        self,
        structures: list[Atoms],
    ) -> list[SinglePointResult]:
        ...

    def relax(
        self,
        structures: list[Atoms],
        parameters: RelaxationParameters,
    ) -> list[RelaxationResult]:
        ...

    def capabilities(self) -> BackendCapabilities:
        ...
```

计划实现：

- `TorchSimBackend`：面向 GPU 批处理和吞吐量测试；
- `ASEBackend`：提供通用、易调试的参考执行路径；
- `SymmetrixBackend`：测试 Sobek、Kokkos、OpenMP 和 CUDA 路径。

统一结果至少包含能量、力、应力、最终结构、优化步数、收敛状态、墙钟时间、设备信息和错误分类。

### 3.5 分阶段弛豫模块 `relaxation`

弛豫由简单的阶段状态机完成，典型阶段为粗弛豫、中等弛豫和精细弛豫。各阶段参数在创建实验时显式给出，包括：

- 力收敛阈值；
- 最大优化步数；
- 晶胞是否允许变化；
- 优化器及其参数；
- 候选保留规则；
- 超时与重试策略。

阶段之间只传递符合保留条件的低能或独特候选。保留规则必须保存到实验快照中，避免筛选过程成为隐含变量。

### 3.6 后端验证模块 `validation`

正式运行前，使用固定的小型结构集合执行能量、力和应力对照。验证模块输出：

- 每原子能量差；
- 力的最大误差和 RMSE；
- 应力误差；
- 弛豫后结构匹配结果；
- 不同数值精度、线程数和批量大小的影响。

只有达到实验参数规定的容差，后端才能进入正式 benchmark。

### 3.7 评价模块 `evaluation`

评价模块包含以下组件：

- `StructureNormalizer`：标准化晶胞和元素顺序；
- `StructureDeduplicator`：去除等价的弛豫结果；
- `ReferenceMatcher`：使用 Pymatgen `StructureMatcher` 判断目标结构是否找回；
- `SymmetryAnalyzer`：在多个 `symprec` 下分析空间群；
- `MetricAggregator`：生成成功率、成本和一致性指标。

主要指标包括 Top-1/Top-k 找回率、首次命中所需候选数、能量差、独特候选比例、失败率以及找回率随候选数、墙钟时间和算力消耗变化的曲线。

### 3.8 编排模块 `orchestration`

负责把实验参数展开为可执行任务清单，并支持本地运行和 Slurm job array。

推荐的任务粒度为：

```text
system_id x candidate_shard x backend x relaxation_stage
```

Slurm job ID 仅作为调度记录，不能作为实验身份。实验和任务 ID 应由规范化参数及输入 ID 计算得到。

### 3.9 报告模块 `reporting`

负责读取评价结果并生成机器可读和适合论文使用的产物，例如 CSV/Parquet、JSON、Markdown 表格和绘图文件。报告中应同时给出科学指标、计算成本、后端参数和失败统计。

## 4. 核心数据模型

### 4.1 `BenchmarkSystem`

表示一个待搜索体系，至少包含：

```text
system_id
formula
normalized_composition
reference_structure_uri
dataset_name
dataset_version
pressure_gpa
provenance
split
leakage_risk
```

### 4.2 `Candidate`

表示一个不可变的 AIRSS 初始结构：

```text
candidate_id
system_id
structure_hash
structure_uri
formula
atom_count
seed
generation_parameters_hash
generator_versions
created_at
```

`candidate_id` 应与实际结构和生成参数绑定，而不是只由随机种子决定。

### 4.3 `RelaxationRun`

表示某个候选在特定后端和阶段的一次运行：

```text
run_id
experiment_id
candidate_id
backend
potential_id
stage
relaxation_parameters_hash
environment_hash
attempt
status
started_at
finished_at
```

### 4.4 `RelaxationResult`

保存弛豫产物：

```text
run_id
final_structure_uri
trajectory_uri
energy_ev
energy_ev_per_atom
forces_uri
stress_uri
optimization_steps
converged
wall_time_seconds
cpu_time_seconds
peak_memory_mb
peak_gpu_memory_mb
error_type
error_message
```

### 4.5 `MatchResult`

保存独立于计算过程的结构匹配结论：

```text
result_id
reference_id
matcher_parameters_hash
is_match
rms_displacement
anonymous_rms_displacement
space_group
symprec
```

## 5. 状态模型

任务状态应使用稳定枚举：

```text
PENDING
RUNNING
CONVERGED
NOT_CONVERGED
INVALID_STRUCTURE
UNSUPPORTED_ELEMENT
NUMERICAL_ERROR
TIMEOUT
RETRYABLE
FAILED
```

程序启动时可将没有有效锁且长时间停留在 `RUNNING` 的任务标记为可恢复状态。重试必须增加 `attempt`，不得覆盖原始失败记录。

## 6. 参数与实验快照

数据集定义和参考结构保存在 `data/benchmark/<dataset>/`。AIRSS 生成与弛豫数据按规范化化学式保存在
`data/airss_structures/<formula>/`。其余参数直接传给 CLI 或 Python API，不拆分为多层 YAML 配置。创建实验时，程序校验参数、展开默认值，并将唯一的完整快照写入 `reports/<experiment_id>/experiment.yaml`。`experiment_id` 由数据集、候选库和规范化后的实验参数生成。

## 7. 推荐目录结构

```text
airss-benchmark/
├── README.md
├── pyproject.toml
├── docs/
│   ├── architecture.md
│   ├── workflow.md
│   └── CHANGELOG.md
├── src/airss_benchmark/
│   ├── cli.py
│   ├── models.py
│   ├── datasets/
│   ├── generation/
│   ├── store/
│   ├── backends/
│   ├── relaxation/
│   ├── validation/
│   ├── evaluation/
│   ├── orchestration/
│   └── reporting/
├── workflows/slurm/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── data/
│   ├── benchmark/
│   │   └── <dataset>/
│   │       ├── csv/
│   │       │   ├── L1.csv
│   │       │   └── ...
│   │       └── references/
│   │           ├── L1/
│   │           │   └── <system_id>.cif
│   │           ├── L3/
│   │           ├── L5/
│   │           └── L8/
│   └── airss_structures/
│       └── <formula>/
│           ├── <formula>.cell
│           ├── generation/
│           │   └── <candidate_id>.cell
│           ├── generation-orig/
│           │   └── <candidate_id>-orig.cell
│           └── relax/
│               ├── ase/
│               ├── torch_sim/
│               └── symmetrix/
└── reports/
```

`benchmark` 保存测试集定义和参考答案；`csv/<level>.csv` 对应 `references/<level>/` 中的参考 CIF，不额外维护重复的总清单。
`airss_structures` 保存生成及弛豫数据。同一化学式存在多个参考多晶型时，它们使用不同 `system_id`，但共享同一个
`<formula>/generation/` 候选库。大型候选库、模型权重、轨迹和弛豫结果不应直接提交到 Git；仓库中只保存小型测试 fixture、manifest、Schema 和获取数据的脚本。
`<formula>/generation-orig/` 保存与候选 ID 对应的 AIRSSpy/buildcell 原始 `.cell` 副本。

## 8. 依赖方向

建议保持以下单向依赖：

```text
models
      ^
      |
datasets  generation  backends  store
      ^         ^         ^       ^
      +---------+---------+-------+
                    |
              relaxation
                    |
         validation/evaluation
                    |
               reporting
```

编排层可以调用各业务模块，但业务模块不应依赖 Slurm。评价模块不应导入具体后端实现，后端也不应包含 benchmark 指标逻辑。

## 9. 测试策略

- 单元测试：参数校验、ID/哈希、状态转换、筛选规则和指标计算；
- 契约测试：所有后端对同一 fixture 满足统一接口和结果 Schema；
- 集成测试：从候选生成到 ASE 小体系弛豫和结构匹配的最小闭环；
- 数值回归测试：固定模型和结构上的能量、力及应力容差；
- 恢复测试：模拟中断、重复提交、超时和损坏的部分结果；
- Slurm 冒烟测试：验证任务分片、环境变量和结果汇总。

测试规模应保持足够小，正式模型权重或超算环境不可作为普通单元测试的必要条件。

## 10. 扩展原则

新增后端时实现 `RelaxationBackend` 契约，不修改评价逻辑；新增生成式 CSP 方法时，将其输出转换为 `Candidate` 或独立的候选来源类型，并复用同一弛豫与评价管线；更换机器学习势时通过参数指定势函数，不在业务代码中硬编码模型名称。

该边界设计确保未来可以增加新数据集、新势函数、新调度系统或新评价标准，而不需要重写已验证的候选库和计算结果。
