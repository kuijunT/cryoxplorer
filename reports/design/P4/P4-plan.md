# CryoXplorer P4-B · 三个 Generator 的最小接入计划

基线为 `82c7fdeb7f`，核查日期为 2026-11-18。实施顺序为 PyXtal → MatterGen → CrystalFlow → 联合回归 → 用户 CLI 验收。**每个后端先独立通过真实生成和工作流验收，再标记可用**。权重、环境或设备不足时记录阻碍，后续后端的独立开发仍可继续。本文的 YAML 字段、注册名和命令均为目标设计。上游版本、许可证和真实试验依据见 [P4-A 报告](P4-analysis.md)。

**实施前验证。** MatterGen、CrystalFlow 的每种拟开放模式都先在自己的 Python 环境里跑上游入口。记录解释器、依赖版本、实际 GPU、源码提交、权重文件大小和 SHA256、命令、退出码及回读的 2–5 条结构。完整权重、匹配配置和原生生成三项都确认后，再实施该模式的 Adapter。P4-A 中两者均产出 0 条，目前状态为待验证。遇阻时记录第一处错误、缺少的资源、实际产出和复测命令。模拟测试只计入接口验证。

## 一、目标架构与公共交付合同

```mermaid
flowchart TD
    CLI[CLI 或 task YAML] --> REG["P1 Generator Registry<br/>Seed：AIRSS<br/>Candidates：TCSP、PyXtal、MatterGen、CrystalFlow"]
    REG --> L[Local worker]
    REG --> S[Slurm array worker]
    L --> W[同一个任务执行循环]
    S --> W
    W -->|Seed| SEED[AIRSS 准备 seed CELL]
    SEED --> SEARCH[AP Search，纯生成使用 build-only]
    SEARCH --> R[Records 事务发布]
    W -->|Candidates| F[检查 frozen checkpoint]
    F -->|需要准备| A[受监督的准备子进程]
    A -->|Core Python| P[TCSP 或 PyXtal 生成有限候选并导出 CELL]
    A -->|外部 Python 与 P3 bridge| E[MatterGen 或 CrystalFlow 采样与 CELL 转换]
    P --> C[Core 校验与 prepared.json]
    E --> C
    C --> Z[冻结有序候选库]
    F -->|已冻结且验证通过| B[准备待处理候选]
    Z --> B
    B -->|纯生成| R
    B -->|弛豫| AP[AP Relax]
    AP --> R
```

每个新后端均注册为 `kind="candidates"`。P1 的 `normalize_config(data,path,runtime_options)` 只处理算法字段，拒绝未知字段及不适用的覆盖项。资源路径相对于资源 YAML 解析为绝对路径。P2 的 `normalize_conditions` 必须幂等，可在恢复时对已保存条件再次调用。一个 task YAML 选择一个 Generator 和一套权重，多套权重使用独立 run。[Registry](../../../src/cryoxplorer/generation/registry.py) · [资源 YAML 加载](../../../src/cryoxplorer/config/generators.py) · [任务合同](../../../docs/task-contract.md)

Candidates 协议的输出是非空、有序的 `list[Path]`，文件均为 `workdir/candidates/<唯一名称>.cell`。返回 `kind, cells, resource_sha256, generated_count` 及可选 `candidate_errors`。同环境返回声明资源的实际摘要，外部 bridge 已负责前后核对并填入声明摘要。候选 ID 使用 CELL stem。schema 3 的公开路径为 `OUTPUT/FORMULA/generation`，schema 4 为 `OUTPUT/tasks/TASK_ID/generation`，弛豫进入同级 `relax/BACKEND/RUN_ID`。每个候选的实际组成以 Core 回读为准，所有正式发布均经已有事务。[准备与冻结](../../../src/cryoxplorer/generation/frozen.py) · [记录](../../../src/cryoxplorer/records.py)

**数量与错误。** 三种采样器均需有限预算。本计划约定未传 `--num-structures` 时新后端只请求 1 个，明确传入则请求 N 个。按上游输出序号处理，最后不足整批时缩小批次。请求数、模型实际返回端点数、成功交付 CELL 数、有效数和收敛数分别统计。`generated_count` 表示截取或转换前实际生成的端点数。单个端点不可转换时记录原序号与原因，允许非空短池按已有 `inputs_exhausted` 结束。可解析但违反 schema 4 成分条件的 CELL 交给 Core 记录 INVALID。全部无法导出、资源损坏、OOM、进程中断均使准备失败，不发布半批，不用补采掩盖错误。

**种子与身份。** 首期配置显式保存非负整数 seed（建议范围 0 至 2³²−1），并保存批大小、采样步数、有效模型配置、源码版本与资产哈希。固定输入与种子用于复现实验，文件名由工作区生成，恢复依据已冻结的路径和哈希。独立重复实验使用不同 seed。同配置同条件同 seed 的两个任务可能生成同一批结构。GPU 位级复现性须实测。外部环境需核实实际导入的运行端和上游版本与声明一致，登记本地运行端源文件及环境版本清单作为资源；解释器指纹本身不覆盖 site-packages。

## 二、PyXtal · 先交付 CPU 固定组成

**注册与输入。** 新增 `pyxtal → GeneratorSpec("candidates", "cryoxplorer.generation.pyxtal", modes=("formula",), devices=("cpu",))`。使用现有公式/CSV 调用 `prepare(formula,...)`，也接受 schema 4 的 `conditions: {formula: NaCl}`。首期每份资源 YAML 指定一个空间群，不开放任务级覆盖，避免同一条件在两处出现。公式中的正整数计数乘 `formula_units`，保留原输入计量。NaCl × 4 与 Na4Cl4 × 1 均向上游传 [4,4]。拒绝小数占位、非法元素、非正倍数和不兼容的空间群重数。

```yaml
# pyxtal.yaml
space_group: 225
formula_units: 4
seed: 2718
max_count: 10
runtime: {device: cpu, omp_threads: 1, mkl_threads: 1}
```

**具体实现。** 在准备子进程中延迟导入 PyXtal，固定 3D、原子模式、常规晶胞、force_pass=False。一个任务共用一个 NumPy Generator，按 N 个样本分别调用 `from_random(random_state=rng, max_count=...)`。确定性输入错误立即失败，单次随机尝试耗尽记录为该样本失败。有效结构通过 `to_pymatgen` 交给现有 `export_candidates`。首期将空间群定义为严格匹配，使用 `SpacegroupAnalyzer(structure, symprec=0.01, angle_tolerance=5.0)` 复核实际群号，将距离容差（Å）和角度容差（度）写入有效配置。成功识别但群号不同（含更高对称性）记为“空间群未命中”，记录期望与实际群号；分析器无法判断则记为“空间群识别失败”，保留错误原因。两者均跳过该候选，与输入重数不兼容、随机搜索耗尽分别统计。核对完整晶胞计数后再导出。沿用现有“实际约化式-时间-序号-UUID6.cell”命名。

**环境与资源。** 当前 `.Structure-search` 为 Python 3.12.9，常规 import 路径未安装 PyXtal。P4-A 用该解释器和解包的官方 1.1.5 wheel 完成 3 个 NaCl 的空间群和 CELL 验证，支持直接 API 路线。正式开发前按仓库约定申请将 [PyXtal](https://github.com/MaterSim/PyXtal) 作为可选依赖安装到该环境，先检查解析器是否会改动既有科学包。Core 的常规 CLI 启动不导入它。无模型权重；登记已安装版本、实际使用的 Wyckoff/Hall 表、元素与距离资料以及生成实现的文件哈希，用官方 wheel 摘要标记发行来源。

**安装与检查。** 经批准后在 CryoXplorer 的 Python 中执行以下命令。PyXtal 使用包内对称性表，无需准备权重。随后运行第七节的 PyXtal 命令，用同一组容差回读全部 3 个 CELL，检查每个结构均为 Na₄Cl₄、225 群。

```bash
uv pip install --python /home/taokuijun/.Structure-search/bin/python 'pyxtal==1.1.5'
/home/taokuijun/.Structure-search/bin/python -c 'from pyxtal import pyxtal; x=pyxtal(); x.from_random(3,225,["Na","Cl"],[4,4],random_state=2718); assert x.valid'
```

## 三、MatterGen · 外部 Python，一个模型目录对应一种任务能力

**注册。** Core 模块 `cryoxplorer.generation.mattergen`，外部模块 `cryox_mattergen`。注册 candidates，首发 modes 仅 `("unconditional",)`，设备先声明 `("cuda",)`。有关联元素集合的实测通过后扩为 `("unconditional","chemical_system")`。Core 仅读本地 YAML、文件和任务条件，不导入 torch、模型或上游包。

```yaml
# mattergen.yaml
model_dir: ./models/mattergen_base
seed: 2718
sampling_batch_size: 2
runtime: {python: /absolute/envs/mattergen/bin/python, device: cuda, timeout: 1800}
```

```yaml
# mattergen-task.yaml
version: 1
generator: mattergen
generator_config: mattergen.yaml
tasks:
  - task_id: mg-base-01
    generation_mode: unconditional
    conditions: {}
```

**调用和条件。** 外部 `prepare_task` 调用上游 `mattergen.scripts.generate.main`，传本地 `model_path`、私有输出目录、精确批数、seed、`record_trajectories=False`。使用返回的 Structure 列表。整批一次调用，最后的余数如需第二次调用，使用确定的独立子种子并分开输出目录，测试不能重复第一批；若实测重复加载成本高，再复用上游 CrystalGenerator 的单次模型加载。新 run 读取 `config.yaml`、实际选定的 `checkpoints/last.ckpt`、实际使用的 sampling YAML，通过 `resource_files` 冻结，拒绝 LFS 指针、缺失文件和不匹配的配置。固定上游提交 `92423660` 及其对应 API；包名相同不代表提交一致。

**第二次独立验收。** 改用 `chemical_system` 权重，资源 YAML 中增加显式正数 `diffusion_guidance_factor`（测试值 2.0），任务使用 `generation_mode: chemical_system`、`conditions: {elements: [Li, O]}`。规范化元素、排序并拒绝重复及训练域外元素；上游参数为 `properties_to_condition_on={"chemical_system":"Li-O"}`。计划选择“实际元素集合恰好相等”的合同，Li₂O、LiO 均可接受，单质或多出元素记 INVALID。无条件任务仅接受空条件和首期白名单基础模型。不同模型目录的任务使用独立 run。

**部署。** 采用 Python 3.10、匹配上游的 Torch 2.2.1 / cu121、PyG 二进制扩展和 Lightning 2.0.6。实际权重由用户提供或批准后从官方来源取得并对照 SHA256。P4-A 的环境缺依赖，当前所核查权重副本为指针。验收时先原生生成两条，再走 bridge。CUDA 不可用时报告运行环境错误。首期不公布 CPU 能力。

**安装、权重与原生验收。** 以下命令在经批准的独立工作目录和已分配的 CUDA 节点运行，需要 uv、Git 和 Git LFS。示例先验证基础模型。化学系统验收改拉 `checkpoints/chemical_system/**`，改用该模型目录并显式传入元素条件与引导强度。

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/microsoft/mattergen.git mattergen
cd mattergen
GIT_LFS_SKIP_SMUDGE=1 git checkout 92423660a8bd70e83679086e88f88596d484dc16
uv venv --python 3.10 .venv
uv pip install --python .venv/bin/python -e .
git lfs pull --include='checkpoints/mattergen_base/**' --exclude=''
ckpt=checkpoints/mattergen_base/checkpoints/last.ckpt
git show "HEAD:$ckpt" | sed -n 's/^oid sha256://p' | awk -v f="$ckpt" '{print $1 "  " f}' | sha256sum -c -
out=$(mktemp -d)
.venv/bin/python - "$out" <<'MG'
import sys
from pymatgen.core import Structure
from mattergen.scripts.generate import main
rows = main(output_path=sys.argv[1], model_path="checkpoints/mattergen_base",
            batch_size=2, num_batches=1, seed=2718, record_trajectories=False)
assert isinstance(rows, list) and len(rows) == 2
assert all(isinstance(s, Structure) and len(s) > 0 for s in rows)
MG
```

此提交的 main 返回 Structure 列表，同时写 extxyz 和 CIF 压缩包。验证时从磁盘回读，与返回列表逐项核对组成和长度。源码中 generate 在每次调用入口用 seed 重置 Python、NumPy 和 Torch RNG，批内连续采样；输出请求量为 batch_size × num_batches。补测 N=3、批大小 2：第一次请求 2×1，余批请求 1×1，分别记录种子与输出目录；重复整次实验对比结构和顺序。化学系统按 CELL 中正计数元素构成无序集合，再与请求集合比较，禁止仅检查子集。原生验收后，将 YAML 的 runtime.python 指向上面的解释器，再执行第七节对应 CLI。

## 四、CrystalFlow · 独立验收 CSP，再开放 DNG

**注册。** Core 模块 `cryoxplorer.generation.crystalflow`，外部模块 `cryox_crystalflow`。注册 candidates，首发 modes 为 `("formula",)`，设备为 `("cuda",)`。固定计数组成走 `prepare`，schema 4 走 `prepare_task`，两者调用同一段外部采样代码。DNG 通过真实验收后增加 `"unconditional"`。

```yaml
# crystalflow.yaml
model_dir: ./models/CSP-mp-20
source_root: ./upstream/CrystalFlow
seed: 2718
sampling_batch_size: 2
ode_steps: 100
runtime: {python: /absolute/envs/crystalflow/bin/python, device: cuda, timeout: 1800}
```

**CSP 输入与输出。** 用户输入 Na4Cl4 表示 4 Na 和 4 Cl，禁止自动约分和小数截断。每个任务处理一个完整计数的公式。外部模块从锁定的源码位置加载 `scripts/eval_utils.py:load_model(load_data=False)`、`scripts/sample.py:SampleDataset` 与该版本的 `diffusion` 或 `model.sample`，使用上游坐标及晶格转换。以候选顺序构造 pymatgen Structure，严格比对实际元素计数。将 `N=ode_steps`、公开示例中的 anneal_coords 与 slope=5 等采样设置固定在有效配置。禁止从模型目录随意挑选最新 checkpoint。要求目录内只有一个可选权重，校验 `hparams.yaml`、被加载的 scaler 和 `.ckpt`；核实 `decoder.pred_type=false`、无额外引导、权重键与架构匹配，不能仅凭目录名称或上游宽松加载的返回状态判定。

**DNG 增量。** 换用经验证的 `DNG-mp-20` 目录，确认 `pred_type=true`，条件为空；使用上游 `scripts/generation.py:SampleDataset("mp_20", N, {})` 的原子数先验和对应采样参数。外部端直接消费端点，避免上游 CLI 将 `eval_gen.pt` 写入模型目录。固定 Python/NumPy/Torch/CUDA 的 RNG，记录批大小、先验和步数。不能为了得到不同化学式而删除相同组成的有效样本。

**部署与交付。** P4-A 审阅源码 v1.0.1，权重 release 为 v1.0.0-alpha.1。先用实际 `hparams.yaml`、键和小样本确认组合；存在不兼容时优先验证权重配套 tag 并固定该组合。采用 Python 3.11、上游 Torch 2.3.1 / cu121、PyG 2.5.3、Lightning 2.3.2，核实 chemparse、SMACT、torch_scatter 等导入。脚本使用同目录绝对导入 eval_utils，集成测试必须从任意工作目录在外部解释器 `-I` 下运行。允许在外部 Adapter 内按已校验的 source_root 定位 scripts 和 PROJECT_ROOT。声明实际用到的上游采样脚本、配置、模型实现、权重和 scaler 文件。项目只交付调用代码，GitHub 权重再分发许可待核实。

**安装、权重与原生验收。** 下列为 Linux/cu121 示例，在独立工作目录运行。需要 conda、Git、curl、unzip 和已分配的 GPU。模型资产由使用方确认可用后准备，已准备相同 ZIP 时可复用。

```bash
git clone --branch v1.0.1 https://github.com/ixsluo/CrystalFlow.git
cd CrystalFlow
export PROJECT_ROOT="$PWD"
conda create -y -p "$PWD/.cf-env" python=3.11.9 pip
cf="$PWD/.cf-env/bin/python"
"$cf" -m pip install torch==2.3.1 torchvision==0.18.1 torchaudio==2.3.1 --index-url https://download.pytorch.org/whl/cu121
"$cf" -m pip install torch_geometric==2.5.3
"$cf" -m pip install pyg_lib torch_scatter torch_sparse torch_cluster torch_spline_conv -f https://data.pyg.org/whl/torch-2.3.0+cu121.html
"$cf" -m pip install lightning==2.3.2 finetuning_scheduler hydra-core omegaconf python-dotenv wandb swanlab rich p_tqdm pymatgen pyxtal smact matminer einops chemparse torchdyn
"$cf" -m pip install -e .
curl -fL -o ckpt-v1.0.0.zip https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip
echo 'e0fa32e383d46f8d051859d90e3a11313970cabca2b0688ac9d4ed6e0156d728  ckpt-v1.0.0.zip' | sha256sum -c - && unzip -n ckpt-v1.0.0.zip
out=$(mktemp -d)
"$cf" scripts/sample.py --model_path "$PWD/ckpt-v1.0.0/CSP-mp-20" --save_path "$out/csp" --formula Na4Cl4 --num_evals 2 --batch_size 2 --ode-int-steps 100 --anneal_coords --anneal_slope 5
```

用该源码的 `scripts/eval_utils.py:load_model` 检查真正选中的文件。它以 `strict=False` 加载，且捕获读取 scaler 的异常。验收时对照 checkpoint 的 state_dict 与实例模型的键、形状及加载后推理参数值，记录所有差异；任何未解释的缺失、额外键或形状不符均阻止放行。逐个确认实际采样所需的 scaler（训练时用于数值缩放的对象）已加载到正确属性，核对其字段顺序、维度及有限数值。可选 scaler 缺失须根据该模型的推理路径说明原因。记录源码 SHA、hparams、权重及所用 scaler 的摘要，并回读两个端点检查 Na/Cl 各 4 个。DNG 用对应权重和 P4-A 第五节的原生命令另测。最后将已验证的解释器与模型目录填入 YAML，运行第七节 CrystalFlow CLI。

## 五、接口缺口及最小变更

| 源码位置 | 判断与处理 |
| --- | --- |
| P1 Registry、配置 | 描述符已支持 modes、devices、external_adapter，CLI 从 Registry 构建 choices。算法专属默认值放各自 normalize_config。每个 run 的目标权重与模式适配性由其 Adapter 校验。 |
| P2 公式快捷入口 | task YAML 经 normalize_conditions，传统 formula/CSV 不经过同一模式检查。MatterGen 无 formula 支持；CrystalFlow DNG 权重不能收到 formula。前者应在新 run 发布前拒绝，后者在 Adapter 的条件校验或公式准备入口核对模型配置。 |
| P3 外部环境必填 | validate_configuration 目前允许没有 runtime 的后端走 Core，也允许仅声明了 external_adapter 的后端省略 python。normalize_config 收到的数据已移除 runtime，Adapter 无法在此判断。两个深度模型需要在新 run 创建前明确报错。 |
| 备选通用修复（须先证明必要性） | 在 GeneratorSpec 末尾增加默认 False 的 requires_external_python，在已有 generation.runtime.validate_configuration 的 replay 短路之后、空 runtime 提前返回之前验证必填解释器。该函数已有 spec 和 descriptor，可同时用现有 modes 拒绝无 tasks 且不支持 formula 的新生成请求。保留原 devices 验证。无需把模型名写进 Workflow 或给 bridge 增加消息字段。AIRSS/TCSP 和可选外部测试 Adapter 沿用默认值及 formula 声明，已保存 run 的哈希和恢复路径不变。针对上述两个负例测 run 目录未发布，另测可选 backend 无 python、旧冻结库恢复和 replay 无 Generator 探测。 |
| CELL 导出 | Core 的 export_candidates 依赖 cryoxplorer，且 Core 包要求 Python ≥3.12；P3 finalizer 仅接收 CELL。让两个外部模块复用一个普通的外部写 CELL 函数，调用 pymatgen→ASE 和离线 CASTEP writer，分数坐标精度 16、独占创建。名称含实际组成、安全的批内唯一全局序号，可采用与 Core 相同的日期和 UUID6 风格。用共享测试样本对照 Core exporter 的顺序、晶格、元素、周期坐标及命名。不同进程之间只传文件，无需迁移 Core exporter 或新增 CIF/张量版 bridge。 |
| P2 校验与 Records | validate_candidate 的 info 仅含组成、约化式及原子数，可验证完整化学计数/元素集合；空间群由 PyXtal 在原结构校验。schema 3 没有逐任务回调时，Adapter 自行检查完整计数。缺少电子物性验证与本期交付无关。 |
| Frozen、Resume、AP、Local/Slurm | 现有资源哈希、prepared.json、输出意图和终态 JSON 已提供一致性。完整冻结后只重放待处理输入，冻结前中断允许从头采样。bridge 检查解释器、资源和候选相对路径。GPU 本地 workers=1，Slurm 正数 GPU GRES，两者共用同一 worker。无需更改这些模块。 |

**Core 变更门槛。** P4 优先通过既有 Adapter 接口接入。凡涉及 Core 行为的修改，先用最小用例复现限制，指出具体函数或数据合同，并说明 Adapter 为何无法满足需求。只有证据成立才采用最小通用修复；例如，只有确认现有接口无法在提交前拒绝缺失解释器的配置，才考虑上表的 `requires_external_python`。合入前对照基线验证 AIRSS 的 Seed/AP Search、TCSP 的有限候选生成，以及 P1 注册、P2 校验与恢复、P3 外部运行和 Local/Slurm 执行。任何相关回归都须先解决。

Bridge 自身不校验完整的第三方环境。建议为两个外部运行端交付一个独立轻量 Python 包，安装在各自环境中，入口模块按需导入各自依赖。Core 可显式声明运行端文件/构建摘要并由外部端核对实际导入文件；模型权重按文件冻结，不把完整环境目录纳入重复散列。外部 CELL 写函数随该小包交付，不新增插件框架。

## 六、实施清单与测试门槛

以下均为拟变更文件。每完成一项即更新 [使用说明](../../../docs/usage.md)、[模块变更记录](../../../docs/module-change-history.md) 和对应 Generator 合同；P3 必填规则落地时补 [runtime 文档](../../../docs/generator-runtime.md)。仅在出现可复现的新环境故障时补 troubleshooting。

| 顺序 | 新增或修改 | 单独放行条件 |
| --- | --- | --- |
| 1 PyXtal | 新增 src/cryoxplorer/generation/pyxtal.py、tests/unit/test_pyxtal_adapter.py、tests/integration/test_pyxtal_workflow.py；修改 registry.py 和根 pyproject.toml 的可选依赖 | fake API 单测覆盖错误群号、计数、重试预算、同 seed。真实 CPU 生成 NaCl ×4、225 群 3 条，导出后独立回读成分和群号；对照 225 群 NaCl ×1 负例。再跑一次冻结后恢复和单条弛豫。 |
| 2 MatterGen | 新增 generation/mattergen.py、external/generators/pyproject.toml、该包内 cryox_mattergen.py 与 CELL 写函数、tests/unit/test_mattergen_adapter.py、tests/integration/test_mattergen_workflow.py；更新 Registry 注册。涉及 Core 行为的 runtime 变更及对应测试按第五节门槛决定 | 先验证无条件，后单独验证 chemical_system。分别对照上游原生入口与经 bridge 生成的 2–5 条；核对组成、计数、无轨迹与只读权重。用伪样本稳定覆盖 Li₂O/LiO/单质/外来元素。无真实 GPU 和权重时仅登记自动化通过。 |
| 3 CrystalFlow | 新增 generation/crystalflow.py、同一外部包内 cryox_crystalflow.py、tests/unit/test_crystalflow_adapter.py、tests/integration/test_crystalflow_workflow.py；更新注册与外部包模块清单 | 先验收 Na4Cl4 的 2 条 CSP，确认每条 8 原子；再以另一权重验证 DNG 的 2–5 个实际端点，逐条比对上游张量、晶格与 CELL。混合组成路径用固定 fixture 必测，不把一次小样本的多样性当成硬指标。 |
| 4 联合回归 | 复用 tests/unit 中的 registry、shared_export、external_generator、task_recovery、task_execution、slurm_workflow 及 AIRSS/TCSP 用例 | 新后端即使未安装也能打开 Core CLI。先跑各后端专项，再跑全部 unit。比较基线已有 schema 3/4、publication intent、旧冻结哈希和 AIRSS/TCSP 输出约定。 |
| 5 用户 CLI | 将下面通过实测的示例写入 usage，登记解释器、模型 SHA、命令、退出码、实际数及失败原因 | 在全新临时 run/output 运行 CLI、status、resume，先本地，再经 Slurm dry-run 核对资源，在已获资源的节点做短作业验证。分别验收纯生成与含弛豫任务。 |

**兼容性验收。** seed、缺省采样数 1、空间群容差和推理批大小只在对应新 Adapter 生效。沿用 P1 配置分派、P2 候选校验和 P3 资源隔离。用相同输入比较变更前后 AIRSS/TCSP 的有效配置、数量和停止原因，并用已有冻结数据恢复；旧配置缺少新字段时仍按原行为执行。

上表中 generation/ 的 Core 相对路径均位于 src/cryoxplorer/。独立运行端安装需事先获得环境与依赖变更授权。PyXtal 可选包、[MatterGen](https://github.com/microsoft/mattergen) 与 [CrystalFlow](https://github.com/ixsluo/CrystalFlow) 的固定环境分别管理，不向主项目声明两个互不兼容的 Torch 依赖栈。

| 跨后端测试 | 可判定的通过标准 |
| --- | --- |
| 普通及异常计数 | N=1、N=3/batch=2、未给 N、部分结构无法转换、全空分别验证。无越界、重复序号或假成功。全空失败，短池数和 candidate_errors 可追到原生样本序号。 |
| 数据完整性 | 对照上游端点与 CELL 的晶格矩阵、元素顺序、周期等价分数坐标（绝对误差 1e−8）；验证 schema 4 实际组成、候选 ID、输入 SHA 和发布路径。错误路径、重复名、篡改 CELL/权重/config/scaler 必须报错。 |
| 恢复与独占 | 用 fake sampler 计调用次数。在采样中断、完整 prepared 后中断、结构发布后终态 JSON 前中断；验证仅第一种可重新采样，后两种不重复写结构/提交。并发同任务始终单 writer。 |
| 隔离与资源 | 独立解释器 -I 可 import 对应运行端，主环境无重型 imports。用 fake GPU/Slurm 检查可见设备、CPU slot、超时清理、SIGTERM 和本地 workers 限制。真实测试另记 GPU 型号、峰值显存、批大小、耗时。 |
| 科学验收 | 每后端先跑上游再跑等价配置的 CryoXplorer；固定种子可重现程度按设备实测，不要求两个 run 的 UUID 相同。每个首发后端用一个有效候选在受控测试目录经已有 AP 弛豫，核对结果身份、组成和终态。科学收敛以 Records 实际状态为准。 |

## 七、用户 CLI 验收示例

在独立临时目录放置上文配置，替换环境与资产路径。CrystalFlow CSP 可以走公式入口；DNG 采用与 MatterGen 相同的 task YAML 外形，指定自身 Generator、DNG 权重配置、任务 ID 和空条件。

```bash
cryox run --generator pyxtal --generator-config pyxtal.yaml --formula NaCl \
  --generate-only --num-structures 3 --run-dir runs/px --output-dir outputs/px
cryox run --task-config mattergen-task.yaml --generate-only --num-structures 2 \
  --workers 1 --run-dir runs/mg --output-dir outputs/mg
cryox run --generator crystalflow --generator-config crystalflow.yaml --formula Na4Cl4 \
  --generate-only --num-structures 2 --workers 1 --run-dir runs/cf --output-dir outputs/cf
cryox status runs/mg --json
cryox resume runs/mg
cryox run --task-config mattergen-task.yaml --num-structures 2 --executor slurm \
  --gres gpu:1 --cpus-per-task 1 --workers 1 --dry-run \
  --run-dir runs/mg-slurm-check --output-dir outputs/mg-slurm-check
```

第七节的命令用于 Adapter 实施后的验收。届时在项目根目录设置 `CRYOX_ROOT="$PWD"`，用两个资源 YAML 中各自的解释器执行 `uv pip install --python "$GEN_PY" "$CRYOX_ROOT/external/generators"`（GEN_PY 为相应解释器的绝对路径），再用该解释器的 `-I -c 'import cryox_mattergen'` 或 `-I -c 'import cryox_crystalflow'` 检查 bridge 能导入运行端。逐个执行 `cryox status runs/px --json`、`cryox status runs/mg --json`、`cryox status runs/cf --json`，对照终态记录与实际 CELL。

真实 Slurm 短作业按站点填写 partition/account，并用独立目录提交。弛豫验收另建一组 run/output，将纯生成命令的 `--generate-only` 替换成现有可用的 `--backend` 与匹配模型配置。生成的 runtime.device 和弛豫的设备设置分别核对。

**范围审查。** P4 只扩展现有 Generator Adapter。外部 Generator 仅调用模型、检查输出能否转换并导出 CELL。任务调度、运行环境配置与进程管理、候选统一校验、冻结、Records 发布和断点恢复均复用 Core 的 P1/P2/P3 机制。训练、在线下载、任意性质、MatterGen 固定公式、自定义 DAG、多 GPU 常驻服务和扩散步级恢复各自需要新的科学资产或不同的运行合同，均延后。保留现有短池、文件校验和事务语义，不为三个算法创建公共参数全集、第二套日志状态、候选数据库或独立 Slurm 提交通道。
