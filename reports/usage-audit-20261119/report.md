# CryoXplorer 实际架构、参数与用户测试样例

本报告面向首次使用项目的科研用户。当前支持 AIRSS、TCSP、PyXtal、MatterGen 和 CrystalFlow；默认只生成，显式 `--backend` 才弛豫。MatterGen/CrystalFlow 需要各自的环境、权重和 CUDA GPU。示例中的 `/path/to/...` 必须换成用户自己的资源；每次新任务使用新的 run/output 路径。

本次基于 HEAD `82c7fdeb7fad3717b6c9741215f7c8a7d32afb60` **及其已有未提交修改**检查；工作树快照见 [worktree-before.txt](worktree-before.txt)。Core 环境 Python 3.12.9、ASE 3.26.0、pymatgen 2025.10.7、PyXtal 1.1.5、PyYAML 6.0.3。HEAD 单独并不包含本次看到的全部代码。

## 一、从用户输入到结果

```mermaid
flowchart TD
 U[用户: formula / CSV / task YAML] --> C[cryox CLI: 配置与资源检查]
 C --> E[本地执行器或 Slurm 数组]
 E --> W[共享 worker / workflow]
 W --> A[AIRSS: seed → AP Search/build-only]
 W --> G[TCSP / PyXtal: 有限候选]
 W --> B[MatterGen / CrystalFlow: 独立 Python Bridge]
 B --> G
 G --> F[CELL 校验、prepared.json 和冻结]
 A --> R[Records 原子提交]
 F -->|只生成| R
 F -->|指定 backend| P[AP Relax]
 P --> R
 R --> M[显式 run: match / select / status]
```

`generation/registry.py` 选择算法和协议；`workflow.py` 管任务预算、批次与恢复；`ap.py` 管子进程和取消；`records.py` 校验并提交。结果 JSON 是提交依据，progress 是可重建缓存。Bridge 用独立解释器和 CELL 文件交换结果；Core 不需要安装外部模型的 Torch。冻结完成后恢复复用候选，不重新采样。冻结前中断可能重新准备。

| Generator | 输入/模式 | 生成 | `--num-structures` 未指定 / 指定 N |
|---|---|---|---|
| AIRSS | formula、CSV；seed CELL | AP Search/build-only，CPU | 默认 1 次尝试；N 为尝试上限，失败也消耗尝试 |
| TCSP | formula、CSV | 本地模板+BERTOS；CPU | 默认保留全部候选；N 截取排序池前 N 个；`--topn` 是模板化学式数，默认 10 |
| PyXtal | formula、CSV、formula task | Core Python、CPU；空间群约束 | 默认请求 1 次；N 为 N 次有界构造，拒绝后可能少于 N |
| MatterGen | task：unconditional、chemical_system | 独立 Python、CUDA | 默认 1 个；N 个模型端点，部分转换失败可短池 |
| CrystalFlow | formula/CSV 或 formula task（CSP）；unconditional task（DNG） | 独立 Python、CUDA | 默认 1 个；N 个端点；CSP 原样保留完整晶胞计数 |

MatterGen chemical_system 要求实际元素集合恰好等于输入，**不是固定配比**。CrystalFlow `Na4Cl4` 是 8 原子，不会约成输入 NaCl。`GENERATED` 是生成记录，`CONVERGED`/`NONCONVERGED` 是弛豫状态，`INVALID` 是不符合条件或无法接受的候选；任务 `DONE` 不等于全部收敛或命中参考结构。

## 二、`cryox run` 参数

以下为当前代码实际接口；`--help` 未列出全部默认值。互斥输入必须选一种，`--formula` 和 `--csv` 可各自重复；多个 CSV 各创建独立 run，本地顺序执行。

| 分组 | 参数 | 默认与作用 |
|---|---|---|
| 输入 | `--formula FORMULA`、`--csv CSV`、`--task-config YAML` | 三者互斥；task YAML 选择一个 Generator 和一组任务 |
| 输入 | `--seed-cell FILE` | AIRSS seed 覆盖；与 task/replay 组合受限 |
| 输入 | `--input-candidates DIR` | 重放现有 CELL，必须显式 `--backend`；不重新生成 |
| 生成 | `--generator` | `airss`；可选 `tcsp,pyxtal,mattergen,crystalflow` |
| 生成 | `--generator-config YAML` | 默认查对应内置配置；PyXtal/模型资源通常需显式文件 |
| 生成 | `--generate-only` | 不指定 backend 已默认生成；与 `--backend` 冲突 |
| 生成 | `--num-structures N`、`--topn N` | 正整数，含义见上表；topn 仅 TCSP |
| 预算 | `--chunk-size N`、`--candidate-timeout SEC` | 默认 1、600；候选超时按 AP 批大小计；同时约束准备子进程 |
| 预算 | `--max_running_time SEC` | 默认不限制；每 formula/task 墙钟预算 |
| 弛豫 | `--backend symmetrix\|ase\|torch_sim` | 未指定则生成；指定后生成+弛豫 |
| 弛豫 | `--model PATH`、`--calculator TEXT` | 二选一；模型型后端需有效本地模型 |
| 弛豫 | `--optimizer FIRE\|BFGS`、`--fmax`、`--max-iterations`、`--pressure` | 默认 FIRE、0.1 eV/Å、200、0.001 GPa |
| 弛豫 | `--device`、`--batch-size`、`--keep-trajectories` | device 默认 cpu；batch 默认 1，仅 torch_sim 支持大于 1；可选保留轨迹 |
| 资源 | `--omp-threads`、`--auto-threads`、`--mkl-threads` | OMP 默认 1，与 auto 互斥；MKL 默认 1；这是弛豫设置，生成 runtime 可单独覆盖 |
| 执行 | `--workers`、`--executor local\|slurm`、`--dry-run` | 默认 1、local、关闭；CUDA 本地使用 1 worker；dry-run 是准备预览，**不是零写入** |
| 执行 | `--ap-executable PATH`、`--no-progress` | 默认 `ap`；后者关闭进度显示 |
| 输出 | `--run-dir DIR`、`--output-dir DIR` | 控制记录与结构根目录；默认 `TASK_ROOT/runs/RUN_ID` 和 `TASK_ROOT/outputs/RUN_ID`，同一 ID |
| Slurm | `--partition --account --time --mem --gres --exclude --activate-script --cpus-per-task` | 默认未指定；资源选项需 `--executor slurm`；CUDA 需 GPU GRES |
| Slurm | `--array-batch-size`、`--max-retries` | 默认 1001、2 |
| 调度工具 | `--sbatch`、`--squeue`、`--sacct` | 默认同名可执行文件 |

TASK_ROOT：CSV 为其实际父目录；无 CSV 时显式 AIRSS seed 为其父目录；公式为启动目录；task YAML 为其父目录。多个 CSV 各用自己的父目录；显式双目录对多 CSV 是容器。目录冲突拒绝覆盖，已有 run 用 `resume`。`--model`/`--calculator` 互斥；未选 backend 时不能传 `--device`、`--fmax` 等弛豫专属设置。生成设备在 YAML 的 `runtime.device` 中设置，和 CLI 的弛豫 `--device` 是两项设置。

## 三、各 Generator 的 YAML

YAML 相对路径相对配置文件位置解析。task YAML 的 `generator_config` 也相对 task 文件；运行时 `python` 保留虚拟环境链接。完整细节见 [Generator runtime](../../docs/generator-runtime.md)。

| Generator | 字段 | 规则 |
|---|---|---|
| AIRSS | `seed_cell` | 默认 `ref_seed.cell`；`--seed-cell` 优先 |
| TCSP | `resource_root`；可选 `database,template_dir,embeddings,model_dir,tokenizer_dir,save_metadata` | root 必填；相对 root 的默认资源布局；metadata 默认 false；topn 在 CLI，不能写 YAML |
| PyXtal | `space_group,seed,formula_units,max_count` | 前两项必填；群 1–230、seed 0 至 2³²−1；后两项默认 1、10。严格复核 `symprec=0.01 Å`、角容差 5° |
| MatterGen | `model_dir,source_root,environment_file,seed,sampling_batch_size,diffusion_guidance_factor` | 前四项必填；batch 默认 2，guidance 默认 2.0；模型须对应 base 或 chemical_system |
| CrystalFlow | `model_dir,source_root,environment_file,seed,sampling_batch_size,ode_steps` | 前四项必填；batch 默认 2、ODE 100；CSP/DNG 配置须匹配 checkpoint |
| 共用 `runtime` | `python,device,omp_threads,mkl_threads,cuda_visible_devices,timeout,env` | device 默认 cpu；两个深度模型必须 `python` + `device: cuda`；环境变量不能覆盖受管理的设备/线程变量 |

模型环境为独立 uv 环境；需要安装 `external/generators` 轻量包及预先创建的版本清单。官方源码 commit、模型 SHA256 和本机路径见 [实测报告](../implementation/p4-deep-generators-20261119/report.md)。安装步骤见 [installation](../../docs/installation.md)。当前外部模块资源从 editable Core 源码 checkout 定位，非 editable Core wheel 未验证。

## 四、用户测试样例

以下命令假设在项目根目录、Core 环境已激活。真实生成会产生新文件；不要复用已有 run/output。标记说明：**实测**指此前相同模式确曾执行；**配置/语法核对**不代表本次运行了模型；模型/GPU 示例需要正式分配。

### 1. AIRSS：单公式与 CSV（配置/语法核对）

创建自己的 AIRSS seed，例如按 [README Quick Start](../../README.md#quick-start-one-airss-candidate) 准备 `my-seed.cell`；纯 AIRSS 仍需要 `ap`/`buildcell`。

```bash
cryox run --generator airss --formula Si --seed-cell my-seed.cell \
  --num-structures 2 --run-dir runs/airss-demo --output-dir outputs/airss-demo
printf 'formula\nSi\nC\n' > my-formulas.csv
cryox run --generator airss --csv my-formulas.csv --seed-cell my-seed.cell \
  --num-structures 2 --run-dir runs/airss-csv --output-dir outputs/airss-csv
```

### 2. TCSP：模板生成（配置/语法核对；已有独立 TCSP 实测）

```yaml
# tcsp-user.yaml
resource_root: /path/to/TCSP
save_metadata: false
```

```bash
cryox run --generator tcsp --generator-config tcsp-user.yaml --formula SrTiO3 \
  --topn 10 --num-structures 5 --run-dir runs/tcsp-demo --output-dir outputs/tcsp-demo
```

资源目录必须包含数据库、模板 CIF、embedding、BERTOS 模型与 tokenizer。候选池耗尽时可以少于请求数，不等于执行失败。

### 3. PyXtal：空间群（已有真实 CPU 和 AP 实测）

```bash
uv pip install -e '.[pyxtal]'
cryox run --generator pyxtal --generator-config examples/generators/pyxtal.yaml \
  --formula NaCl --num-structures 3 --run-dir runs/px-demo --output-dir outputs/px-demo
```

示例的 `formula_units: 4` × NaCl 得 Na4Cl4、225 群。若使用 `--formula Na4Cl4`，要先把自己的 YAML 改为 `formula_units: 1`，否则会请求 Na16Cl16。

### 4. MatterGen：无条件 / 化学系统（已有真实 GPU 实测）

将下列路径替换为已准备资源，并在正式 GPU 分配中运行。创建全新环境清单的方法见 [安装指南](../../docs/installation.md#pyxtal-generator-optional)。

```yaml
# mg.yaml
model_dir: /path/to/mattergen/checkpoints/mattergen_base
source_root: /path/to/mattergen
environment_file: /path/to/mg-environment.json
seed: 2718
sampling_batch_size: 2
runtime:
  python: /path/to/mattergen-env/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

```yaml
# mg-task.yaml
version: 1
generator: mattergen
generator_config: mg.yaml
tasks:
  - task_id: mg-base
    generation_mode: unconditional
    conditions: {}
```

```bash
cryox run --task-config mg-task.yaml --num-structures 3 --workers 1 --omp-threads 2 \
  --run-dir runs/mg-demo --output-dir outputs/mg-demo
```

化学系统另建 YAML：`model_dir` 指向 `checkpoints/chemical_system`，可设 `diffusion_guidance_factor: 2.0`；task 改为 `generation_mode: chemical_system`、`conditions: {elements: [Li, O]}`。使用不同的 run/output。N=3、batch=2 会执行 2+1，余批使用独立确定子 seed；不承诺独立 GPU run 逐位相同。

```yaml
# mg-chemical-task.yaml（先将上述模型配置另存为 mg-chemical.yaml 并修改 model_dir）
version: 1
generator: mattergen
generator_config: mg-chemical.yaml
tasks:
  - task_id: mg-lio
    generation_mode: chemical_system
    conditions: {elements: [Li, O]}
```

```bash
cryox run --task-config mg-chemical-task.yaml --num-structures 3 --workers 1 --omp-threads 2 \
  --run-dir runs/mg-chemical-demo --output-dir outputs/mg-chemical-demo
```

### 5. CrystalFlow：CSP / DNG（已有真实 GPU 实测）

```yaml
# cf.yaml
model_dir: /path/to/crystalflow/ckpt-v1.0.0/CSP-mp-20
source_root: /path/to/crystalflow
environment_file: /path/to/cf-environment.json
seed: 2718
sampling_batch_size: 2
ode_steps: 100
runtime:
  python: /path/to/crystalflow-env/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

```bash
cryox run --generator crystalflow --generator-config cf.yaml --formula Na4Cl4 \
  --num-structures 3 --workers 1 --omp-threads 2 --run-dir runs/cf-demo --output-dir outputs/cf-demo
```

DNG 另建配置将模型改为 `DNG-mp-20`，并新建如下 task 文件：

```yaml
# cf-dng-task.yaml
version: 1
generator: crystalflow
generator_config: cf-dng.yaml
tasks:
  - task_id: dng
    generation_mode: unconditional
    conditions: {}
```

```bash
cryox run --task-config cf-dng-task.yaml --num-structures 3 --workers 1 --omp-threads 2 \
  --run-dir runs/dng-demo --output-dir outputs/dng-demo
```

### 6. 弛豫、匹配与筛选

对**新 run**在生成命令中加入 `--backend symmetrix --model /path/to/model --fmax 0.1 --max-iterations 200`，并使用新的 run/output；安装 AP、Symmetrix 和本地模型后可执行。已有 PyXtal、MatterGen chemical_system 和 CrystalFlow CSP 的真实 CPU 弛豫实测；任意无条件输出元素对应的模型兼容性需自行确认。重放已有结构示例及目录要求见 [usage](../../docs/usage.md#4-generator-configuration-and-frozen-replay)。

匹配公式任务所用参考 CSV 至少包含 `formula,reference_cif`；相对 CIF 路径相对 CSV 父目录。本例需要用户实际准备 MP 或其他参考 CIF，不会自动联网：

```bash
cryox match --run runs/px-demo --csv references.csv --stage both \
  --output reports/px-match/results.csv --structures-output-dir reports/px-match/structures
cryox select --run runs/px-relax --formula NaCl --top-n 3 --output reports/px-select.csv
cryox status runs/px-demo --json
cryox resume runs/px-demo --workers 1
```

`match` 默认 `--stage relax`、`--top-n all`；数值 top-n 仅 relax 可用，并只检查收敛终态。generation/both 必须 all。`ltol=0.2`（相对晶格长度）、`stol=0.3`（归一化位点距离，非 Å）、`angle-tolerance=5°`。按 formula+参考+stage 汇总，成功/失败/未知与单候选行数不同。可选 `--success-output`、`--fail-output`；另写 formula_summary，schema 4 还写 task_summary。给 `--structures-output-dir` 自动复制命中结构。schema 4 使用 `--task-id`；对应参考关系及多组成匹配见 [usage](../../docs/usage.md#5-structure-matching-and-result-interpretation)。

`select` 必须选 `--formula` 或 `--task-id`，只排名已提交且收敛的弛豫结构，默认 top-n=1；task 可用 `--composition` 过滤；`--cp` 复制 RES，`--output` 省略则写标准输出。

### 7. Slurm 和状态

```bash
cryox run --task-config mg-task.yaml --num-structures 3 --executor slurm --gres gpu:1 \
  --cpus-per-task 2 --workers 1 --dry-run --run-dir runs/mg-preview --output-dir outputs/mg-preview
cryox status runs/mg-preview --json
cryox resume runs/mg-preview --executor slurm --gres gpu:1 --cpus-per-task 2 --workers 1
```

按站点设置 partition/account/time/mem；先确认计算节点能读取源码、权重和环境。`resume` 保留已有任务模式和绝对资源路径，执行器/资源选项可调整；`status --watch` 只观察，不能与 `--json` 同时使用。CLI 支持 `--squeue`、`--sacct` 覆盖，resume 还有前表列出的 Slurm 控制项。

## 五、输出与故障排查

公式 run 的结构为 `OUTPUT/FORMULA/generation/*.cell` 和 `OUTPUT/FORMULA/relax/BACKEND/RUN_ID/*.res`；task 为 `OUTPUT/tasks/TASK_ID/...`。控制目录包含 `run.json`、任务进度、日志、`.prepared` 冻结候选及 `records/a*.json`。若开启轨迹才会出现可选 extxyz；不要假定始终存在。实际生成、拒绝、无效、收敛分别看 Records 和日志，不能把解析异常直接当成不匹配。

生成失败先查看 `generation.log`、progress 的 reason、资源路径及依赖；弛豫查看 `ap.log` 和候选终态。模型、运行端、配置或冻结 CELL 的哈希变化会阻止不安全恢复。PyXtal 的不兼容群重数、搜索耗尽、群号不符是不同错误；所有候选被拒绝会失败，部分成功则保留短池。固定 seed 并不保证独立 GPU run 完全一致；同一冻结 run 的恢复不会重新采样。

## 六、验证记录与边界

- 本次实际运行 `run/match/select/resume/status --help`，对照源码确认参数；[validation.log](validation.log) 中 Registry/Adapter 轻量测试 **28 项通过**。本次还解析了 PyXtal 示例和现有四组模型配置及其 task YAML，均成功。本报告未执行新模型推理或 Slurm 提交。
- AIRSS 的 seed/CSV 命令与 TCSP 示例为源码与语法核对，需用户提供实际资源；新建示例文件路径不能假定已经存在。
- PyXtal 三条真实 CPU 生成及单候选 AP 收敛，见 [C1 报告](../implementation/p4-20261119/report.md)。MatterGen/CrystalFlow 四模式原生各 2 条、CLI 各 3 条、conditional/CSP 各 3 条 AP 收敛，见 [C2/C3 报告](../implementation/p4-deep-generators-20261119/report.md)。这些是先前验证，不是本次重复测试。
- 上述 GPU 验证是在正式 Slurm 分配内运行本地 executor；不等同于实际 Slurm array 全链路验证。真实取消 GPU 采样、其他模型及平台、大规模运行均未验证。
- 生成与匹配参数的实现依据：[CLI](../../src/cryoxplorer/cli.py)、[Registry](../../src/cryoxplorer/generation/registry.py)、[Runtime](../../src/cryoxplorer/generation/runtime.py)、[Workflow](../../src/cryoxplorer/workflow.py)、[Records](../../src/cryoxplorer/records.py)、[match CLI](../../src/cryoxplorer/evaluation/matching_cli.py)。
