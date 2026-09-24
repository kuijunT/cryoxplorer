# CryoXplorer

CryoXplorer 提供晶体结构 benchmark 构建、AIRSS 候选生成、结构弛豫、低能筛选、参考结构匹配和 Slurm
任务管理。安装后统一使用 `cryox` 命令：

```bash
python -m pip install -e .
cryox --help
```

## Benchmark 构建命令

使用 `cryox benchmark` 从 Materials Project 或本地 CSV 构建结构 benchmark：

```bash
source /home/taokuijun/.Structure-search/bin/activate
python -m pip install -e .

export MP_API_KEY="<your-api-key>"
cryox benchmark --source mp --dataset crystal_bench_v1 --levels L1 L3 L5 L8 --per-level 200

cryox benchmark --source csv --input structures.csv --dataset local_bench --levels L1 L3 L5 L8 --per-level 200
```

参考 CIF 按难度写入 `data/benchmark/<dataset>/references/<level>/`，对应的分级 CSV 写入
`data/benchmark/<dataset>/csv/`。使用 `cryox benchmark --help` 查看全部参数。

已有包含 `formula` 的 benchmark CSV 时，可单独从 Materials Project 下载参考 CIF。CSV 中存在 MP
`material_id` 时优先精确下载，否则选择该 formula 最低 `energy_above_hull` 的有序结构：

```bash
export MP_API_KEY="<your-api-key>"
python scripts/download_mp_references.py \
  --csv data/benchmark/CSPbenchmark/csv/L1.csv
```

默认原地更新输入 CSV 并新增 `reference_cif` 列；找不到有效 MP 结构的行写入 `无`。使用
`--output-csv PATH` 可以把结果写到另一个 CSV。增加 `--output-dir PATH` 后才会下载参考 CIF，并把实际
CIF 路径写入该列；增加 `--missing-csv PATH` 后才会额外输出缺失记录。用于匹配时可执行：

```bash
python scripts/download_mp_references.py \
  --csv data/benchmark/CSPbenchmark/csv/L1.csv \
  --output-dir data/airss_structures_L1_1000/REF_STRUCTURE \
  --missing-csv data/airss_structures_L1_1000/REF_STRUCTURE/missing.csv
```

## AIRSS 候选生成

`cryox generate` 为一个化学式创建冻结候选库，适合在 Slurm array 的每个任务中调用：

```bash
source /home/taokuijun/.Structure-search/bin/activate

cryox generate \
  --formula Ag3Rh \
  --count 1000 \
  --seed-cell ref_seed.cell \
  --output-dir data/airss_structures
```

`--count` 表示要求的候选总数。已有候选数达到该值时命令成功跳过；已有但不足时命令报错，不会自动追加，避免重提
Slurm 任务时静默改变已经开始使用的候选库。生成结构和原始结构分别保存在 `generation/` 和 `generation-orig/`。

## AP 结构弛豫

`cryox relax` 读取已经冻结在 `data/airss_structures/<formula>/generation/` 中的候选，并通过 `ap run relax`
调用 torch-sim、普通 ASE calculator 或 Symmetrix。运行前先激活安装了 AP 和对应后端的环境：

```bash
source /home/taokuijun/.Structure-search/bin/activate
python -m pip install -e .

cryox relax \
  --formula Ag3Rh
```

该最短命令使用内置的 CPU torch-sim 预设。选择其他内置预设时增加 `--backend ase` 或
`--backend symmetrix`；`--calculator`、`--fmax`、`--batch-size` 等显式参数会覆盖预设。Python API 可通过
`get_relaxation_config("torch_sim")`、`get_relaxation_config("ase")` 或 `get_relaxation_config("symmetrix")`
取得同一份预设。

`cryox relax` 只执行显式给出的化学式；`cryox slurm` 可读取 benchmark CSV 并把去重后的化学式分配给 job array。
`--batch-size` 是 torch-sim 进程内部的向量化批大小，`--max-workers` 是一次命令中同时运行的公式级 AP 进程数。
CPU torch-sim 当前默认 `batch_size=4`。Slurm 还会按 `shard_size=100` 把单个 formula 的候选拆成独立 array task；
ASE 和 Symmetrix 通过 shard 间多进程并行。
每次运行的参数、输入哈希、日志和结果摘要保存在 `data/airss_structures/<formula>/relax/<backend>/<run_id>/`。
默认只保留每个候选的 `.res` 结果；需要同时保留 `.extxyz`、`.traj` 和工作输入时增加 `--keep`。

完成弛豫后，可按 AIRSS `TITL` 中的每原子焓选取同一 formula 最低的 `n` 个收敛结构：

```python
from pathlib import Path

from cryoxplorer.evaluation import select_lowest_energy_structures

selected = select_lowest_energy_structures(
    "DyCu", 10, Path("data/airss_structures_L1_1000"), backend="symmetrix"
)
```

返回的 `RankedStructure` 包含候选 ID、`.res` 路径、总焓、原子数和每原子焓。函数排除 `fail/` 和明确未收敛结果；
有效结果不足 `n` 时会报错，不会静默缩减数量。

也可以使用 `cryox select` 输出同样的筛选结果。`--formula` 同时是 `structures-root` 下的目录名；未指定
`--run-id` 时选择 `summary.json` 状态为 `COMPLETE` 且最近更新的 run：

```bash
cryox select \
  --formula DyCu \
  --structures-root data/airss_structures_L1_1000 \
  --backend symmetrix \
  --top-n 10 \
  --cp reports/selection/DyCu_symmetrix_top10/structures \
  --output reports/selection/DyCu_symmetrix_top10.csv
```

省略 `--output` 时，CSV 写到标准输出。输出包含排名、候选 ID、`.res` 绝对路径、总焓、原子数和每原子焓。
`--cp` 会把筛选出的 `.res` 复制到指定目录并保留原文件；同名同内容可以重复执行，同名不同内容会报错。
使用 `cryox select --help` 查看目录约定、run 选择规则和全部参数。

## 结构匹配

`cryox match` 使用 Pymatgen `StructureMatcher` 将已弛豫的低焓候选与 benchmark 的参考 CIF 比较。它会先检查
约化组成，再允许原胞、晶胞尺度和等价超胞变换，并报告 RMS/最大归一化位移。AIRSS `.res` 的扩展 CELL/SFAC 格式
会被兼容解析。

```bash
cryox match \
  --csv data/benchmark/CSPbenchmark/csv/L1.csv \
  --structures-root data/airss_structures_L1_1000 \
  --backend symmetrix \
  --top-n 10 \
  --output reports/matching/L1_symmetrix_top10.csv
```

可用 `--ltol`、`--stol` 和 `--angle-tolerance` 调整匹配阈值；CSV 中每个候选保留是否匹配、位移指标及不可匹配原因。
默认会把匹配成功的候选 `.res` 复制到 `L1_symmetrix_top10_structures/<formula>/`，并在 CSV 的
`saved_candidate_path` 列记录复制后的路径。可用 `--structures-output-dir PATH` 指定保存目录，或用
`--no-save-structures` 关闭保存。输入 CSV 的 `reference_cif` 列必须指向实际参考 CIF；空值或 `无`
会以一条明确的失败记录写入报告。结果 CSV 同目录还会生成 `success.csv` 和 `fail.csv`：按
`(formula, reference_path)` 汇总 Top-N 候选，只要组内有一条 `is_match=True` 就写入 `success.csv`，否则写入
`fail.csv`；两个文件都新增 `status` 列。可用 `--success-output` 和 `--fail-output` 自定义路径。

## CSV 驱动的 Slurm 任务

`cryox slurm` 将一个或多个 benchmark CSV 固化为计划，使用 job array 提交任务，并合并
`squeue`、`sacct` 和本地结果完整性：

```bash
cryox slurm plan \
  --csv data/benchmark/crystal_bench_v1/csv/L1.csv \
  --candidate-count 1000 \
  --seed-cell ref_seed.cell \
  --backend torch_sim \
  --backend ase \
  --backend symmetrix \
  --batch-size torch_sim=4 \
  --pressure-gpa symmetrix=0.001 \
  --process-chunk-size symmetrix=10

cryox slurm submit reports/slurm/<plan_id> --phase generation --array-concurrency 20 --dry-run
cryox slurm submit reports/slurm/<plan_id> --phase generation --array-concurrency 20
cryox slurm status reports/slurm/<plan_id>
cryox slurm watch reports/slurm/<plan_id> --interval 10
cryox slurm retry reports/slurm/<plan_id> --phase generation --max-retries 2 --dry-run
cryox slurm retry reports/slurm/<plan_id> --phase generation --max-retries 2
cryox slurm submit reports/slurm/<plan_id> --phase relaxation --all-backends \
  --backend-concurrency torch_sim=40 --backend-concurrency ase=40 \
  --backend-concurrency symmetrix=20 --cpus-per-task 1 --mem 8G --time 12:00:00 --dry-run
```

建议先检查 `submit --dry-run` 输出和计划目录中的 `scripts/*.sbatch`，再真实提交。
`retry` 只选择 `PREEMPTED`、`NODE_FAIL`、`BOOT_FAIL` 等可安全重试的任务；OOM、超时和普通程序失败不会被盲目重提。generation 先写入 `.staging/` 并在完整后原子发布；显式重试会保留失败 staging 或不完整 relaxation 目录。
三后端正式提交、分片目录和恢复命令见 [三后端 Slurm 分片弛豫示例](docs/slurm-sharded-relaxation.md)。

## 1. 背景与目标

基于 AIRSSpy 建立一个仅以元素组成或化学式为输入的随机晶体结构搜索基线，并与代表性的生成式晶体结构预测方法进行公平比较。

这一基线并不是“完全无先验”的随机猜测。AIRSS 的 `buildcell` 已能使用空间群、对称操作、晶胞体积、化学式单元数和最小原子间距等约束，生成具有合理几何特征的候选结构。生成式模型同样会学习空间群、Wyckoff 点位和局部配位模式。因此，只有当生成模型在相同候选数量或计算预算下显著提高目标结构找回率、降低搜索成本，或解决随机搜索明显困难的体系时，才能证明其实际优势。

项目需要回答三个主要问题：

1. 经过合理参数化的随机结构搜索本身能够达到怎样的结构找回率？
2. PyTorch 批处理、通用 ASE 和 Symmetrix 三种后端在结果一致性与计算效率上有何差别？
3. 生成式 CSP 方法相对于该随机基线的提升，是否足以超过训练数据、弛豫势和计算预算带来的影响？

## 2. 总体研究路线

研究可分为四个阶段：

1. 安装并验证 AIRSSpy、AIRSS、ASE 和机器学习势环境。
2. 建立一次生成、可跨后端复用的随机初始结构库。
3. 调研并筛选合适的公开测试集，开展并行结构弛豫和搜索。
4. 使用统一的匹配、能量和计算成本指标，与生成式 CSP 报道的结果比较。

## 3. AIRSSpy 与计算后端

### 3.1 AIRSSpy 基础验证

建议使用 [AIRSSpy](GitHub - zhubonan/airsspy: Python bindings for the `buildcell` program for Ab Initio Random Structur) 的开发分支，并记录实际 commit。首先完成小体系的冒烟测试，确认以下环节能够贯通：

- 根据化学式或元素集合生成随机结构；
- 设置或估计 `VARVOL`、`MINSEP` 和 `NFORM`；
- 使用 ASE `Atoms` 传递结构；
- 完成单点能、力、应力和结构弛豫；
- 对结果进行排序、去重及 `.res`/extxyz 转换。

### 3.2 三种后端的定位

| 后端 | 主要用途 | 关注点 |
|---|---|---|
| PyTorch/torch-sim | GPU 上批量处理大量相近规模的结构 | 批量大小、显存、GPU 利用率和吞吐量 |
| 通用 ASE calculator | 兼容常规 ASE 势函数与优化器 | 正确性、可调试性和通用性 |
| Symmetrix + MACE-MPA-0 | 使用优化后的 MACE 执行路径，重点测试 CPU/OpenMP，也可评估 CUDA | 编译配置、线程数、Sobek 路径和结果一致性 |

MACE 模型使用 **MACE-MPA-0**，其常用模型标识为 `medium-mpa-0`。不同后端应尽量使用同一模型权重、数值精度和弛豫设置，以免把模型差异误认为后端差异。

### 3.3 Symmetrix 配置提示

Symmetrix 固定使用 [`bonan-group/symmetrix` 的 `sobek-opt` 分支](GitHub - bonan-group/symmetrix at sobek-opt)，并在实验记录中保存 commit：

```bash
git clone --recursive -b sobek-opt GitHub - bonan-group/symmetrix
cd symmetrix/symmetrix
pip install .
git rev-parse HEAD
```

推荐的 ASE calculator 配置示例为：

```python
from symmetrix import Symmetrix

calc = Symmetrix(
    model_file,
    use_kokkos=True,
    dtype="float32",
    streamed_edges="sobek_r1",
    sobek_jit="auto",
)
```

其中 `streamed_edges="sobek_r1"` 选择 Sobek R1 算法，是当前重点测试的加速路径；`sobek_jit` 控制专用实现的获得方式，两者含义不同。Sobek 需要 Kokkos，因此应同时记录 OpenMP/CUDA 构建选项、`OMP_NUM_THREADS`、编译器和硬件信息。正式大规模运行前，应以能量、力和应力对照测试确认其与标准 MACE/ASE 路径在允许误差内一致。

## 4. 测试集调研任务

测试集不在本指引中预先指定。学生需要系统检索 DeepCSP、OpenCSP 及其他生成式 CSP 论文、代码仓库和补充材料，整理可公开获得的测试组成、参考结构与既有预测结果，并形成候选基准清单。

调研时应重点回答：

- 数据是否公开，能否获得组成、参考结构和明确的数据版本；
- 输入是否与本项目一致，即只给元素组成或化学式；
- 是否覆盖元素、二元、三元及不同晶系和结构复杂度；
- 参考结构来自何处，是否存在训练集或验证集泄漏风险；
- 原论文使用了多少候选、何种弛豫势和怎样的成功判据；
- 是否能够在合理超算预算内完成重复测试。

构建一个测试集调研表，至少列出论文、数据链接、体系数量、组成范围、参考结构来源、训练重叠风险、原始评价方法和推荐使用理由。项目负责人据此确定最终测试集及候选数量。

对于 OpenCSP 相关数据，本项目只考虑**常压任务**，不把高压稳定相或不同压力下的焓排序混入主基准。同时需区分“从组成搜索结构”和“在已知结构上测试势函数能量”这两类任务。

正式大规模计算前，可由学生自行选择少量代表性体系完成端到端功能测试；该集合只用于排查环境、模型覆盖、应力和优化器问题，不用于得出科学结论。

## 5. 随机初始结构的保存与复用

可复现性应以“保存实际生成结构”为核心，而不能只依赖随机种子。`buildcell`、依赖库或随机数实现变化后，同一随机种子未必产生相同结果。

建议每个组成只生成一次候选结构库，并为每个结构保存：

- 唯一 ID 和结构哈希；
- 化学式、原子数、晶胞、元素顺序和分数坐标；
- 空间群或对称性生成条件；
- `VARVOL`、`MINSEP`、`NFORM` 等参数；
- 随机种子、AIRSS/buildcell 和 AIRSSpy commit；
- 原始 `.cell`、`.res` 或 extxyz 文件。

随后所有后端、机器和重复实验均读取同一结构库。这样可以将“候选生成差异”与“后端弛豫差异”分开，也便于以后替换势函数而无需重新随机采样。

## 6. 结构弛豫策略

搜索阶段不宜一开始就设置过小的 force tolerance。一方面，大量高能随机结构没有必要进行昂贵的高精度弛豫；另一方面，过严阈值容易使单个异常结构占用过多计算时间。

建议采用分阶段策略，具体数值在小型测试后确定：

1. **粗弛豫**：使用相对宽松的力阈值和有限步数，快速排除明显高能或失败结构；例如可从 `0.1-0.2 eV/Å` 量级开始测试。
2. **中等弛豫**：对低能候选收紧至约 `0.05 eV/Å`，用于初步排序和去重。适用对象为低能量结构
3. **精细弛豫**：只对最终低能、独特候选进一步收紧至约 `0.01-0.03 eV/Å`，并重新计算能量、力和应力。适用对象为最终进行结构判断的候选

这些数值是起始建议，不是固定规范；应根据体系、优化器和模型稳定性调整，并在所有比较方法之间保持一致。

空间群对弛豫精度和对称性容差非常敏感，因此不应把单一空间群编号作为唯一成功判据。建议以 Pymatgen `StructureMatcher` 的结构等价判断为主，空间群和 Wyckoff 匹配为辅助；对最终候选使用多个 `symprec` 复核，并报告结论是否随容差变化。

## 7. 超算并行测试

可按“测试体系 × 初始结构分片 × 后端”组织 Slurm job array。ASE 和 Symmetrix 后端可按结构或小批任务分发到 CPU 节点。每个任务应能断点续算，并记录成功、未收敛、模型不支持、数值异常和超时等状态。

性能比较至少记录：

- 总墙钟时间与单结构平均时间；
- CPU 核时或 GPU 时；
- 批量大小、显存峰值和 GPU 利用率；
- OpenMP 线程数与并行扩展效率；
- 弛豫成功率、平均优化步数和重试次数。

## 8. 评价指标与公平比较

主要科学指标包括：

- Top-1/Top-k 目标结构找回率；
- 首次找到目标结构所需的候选数量；
- 最低能结构与参考结构的能量差；
- 去重后的有效候选比例和结构多样性；
- 找回率随候选数、墙钟时间和算力消耗的变化曲线；
- 弛豫失败率及不同后端的结果一致性。

随机基线与生成模型比较时，应统一化学组成、每个组成的候选数量、后处理势、弛豫阶段、结构匹配阈值和总计算预算。建议同时给出“按候选数量”和“按实际计算成本”两种比较，避免只报告一个最终成功率。

## 9. 预期成果

项目最终应形成：

1. 经验证的 AIRSSpy 搜索环境及三个后端的性能对照；
2. 带完整元数据的随机初始结构库；
3. 经文献检索、来源核验和泄漏分析后确定的测试集清单；
4. 随机基线与生成式 CSP 的结构找回率和成本曲线；
5. 可供后续论文复用的参数说明、失败记录和结果数据。

## 10. 文献检索起点

以下资料可作为调研起点，不代表预先指定的测试集：

- Pickard and Needs, *Ab initio random structure searching*, [J. Phys.: Condens. Matter 23, 053201 (2011)](https://doi.org/10.1088/0953-8984/23/5/053201)。
- [AIRSSpy](GitHub - zhubonan/airsspy: Python bindings for the `buildcell` program for Ab Initio Random Structur)。
- [torch-sim](GitHub - TorchSim/torch-sim: Torch-native, batchable, atomistic simulations.)。
- Batatia et al., *MACE: Higher Order Equivariant Message Passing Neural Networks for Fast and Accurate Force Fields*, [NeurIPS 2022](https://openreview.net/forum?id=YPpSngE-ZU)。
- Batatia et al., *A foundation model for atomistic materials chemistry*, [arXiv:2401.00096](https://arxiv.org/abs/2401.00096)。
- Wei et al., *CSPBench: A Benchmark and Critical Evaluation of Crystal Structure Prediction*, [arXiv:2407.00733](https://arxiv.org/abs/2407.00733)。
- Wang et al., *OpenCSP: A Deep Learning Framework for Crystal Structure Prediction from Ambient to High Pressure*, [arXiv:2509.10293](https://arxiv.org/abs/2509.10293)。s
