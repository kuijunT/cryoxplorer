# MatterGen 未弛豫结构生成：源码分析与 CryoXplorer 接入方案

当前项目及交付位置：`/home/taokuijun/cryoxplorer`。本报告及附件已从旧目录整体迁入。
原始审查依据仍为下文记录的 `/home/taokuijun/airss-benchmark` 工作树；移动文档不等于已重新审查另一份代码。

日期：2026-11-16。状态：**仅完成源码/环境静态分析，尚未实施接入或执行模型推理。**

## 1. 先给结论

**MatterGen 的生成阶段可以独立于训练、评估和弛豫运行，而且已有返回 `list[pymatgen.Structure]` 的 Python API。技术上可以作为 CryoX 的候选生成器。** 但是，把它像 TCSP 一样提取为少量核心文件，成本明显更高：采样器、GemNet、周期图、模型配置与权重结构耦合，移除训练入口并不意味着可以移除 Lightning、loss 或所有 dataset 文件。[M01][M02][M04][M05][M11][M12]

当前目标还有一个更优先的前置条件：**CryoX 是按 formula 执行的，而公开 MatterGen 基础/属性条件权重主要做元素种类也可变化的材料生成。固定 formula 的 CSP 模式需要适配该模式的权重。** 审查的九个官方 checkpoint 配置没有提供 CSP 专用权重；不能把 `chemical_system='Li-O'` 等价成 `Li2O`，也不能通过关闭断言、删掉原子类型采样项，把现有基础权重称为已经支持固定组成的模型。[M03][M08][M09][M10][M13]

建议：**优先方案 A 的独立环境变体：固定上游 commit，通过独立 Python 环境调用其 Python API，输出未弛豫候选；CryoX 接收结构、导出 CELL 并沿用当前冻结/弛豫/记录机制。** 同环境直接安装目前不合适；内部裁剪仅在外部 API 基线与 CSP 权重前提确认后再评估。没有合适 CSP 权重时，应明确暂停“任意 formula 直接生成”功能，不启动本任务范围外的训练。[M14][C01][C02][C03]

## 2. 审查范围、版本与证据边界

| 对象 | 实际审查对象 |
|---|---|
| 当前 CryoX 项目目录 | `/home/taokuijun/cryoxplorer` |
| 本报告原始源码审查目录 | `/home/taokuijun/airss-benchmark` |
| CryoX Git HEAD | `c0d7c9ccb274fc4ecf4ca08d8485e2934fcfeb5a`；存在大量未提交修改，报告依据工作树，不仅依据 HEAD |
| MatterGen 官方仓库 | <https://github.com/microsoft/mattergen> |
| MatterGen 固定 commit | `92423660a8bd70e83679086e88f88596d484dc16`，commit 时间 2026-08-27，项目声明版本 `1.0.3` |
| MatterGen 本次源码缓存 | `/tmp/cryox-mattergen-source-20261116`；临时目录不作为长期证据唯一来源 |
| 读取方法 | `GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 --filter=blob:none ...`；模型/数据仅保留 Git LFS 指针，未拉取 LFS 内容 |
| 环境检查 | `/home/taokuijun/.Structure-search/bin/python` 的标准库包元数据；未导入或执行 MatterGen |

**目录差异必须保留：** 当前环境的 CryoX editable 安装实际指向 `/home/taokuijun/cryoxplorer`，与原始源码审查目录不同。这里只读取该环境的依赖版本，不使用安装入口证明指定目录功能。之后若执行实验，须先确认目标 checkout/import 路径；本次没有切换安装或修改任一目录的业务代码。

附属证据：

- [environment-audit.json](environment-audit.json)：Python、依赖版本及 editable 路径。
- [static-import-inventory.json](static-import-inventory.json)：配置目标、保守导入闭包、文件行数及 SHA-256；
  [inference-files.csv](inference-files.csv) 提供便于筛选的同一文件清单。
- [source-audit.json](source-audit.json)：相关两方源文件哈希和 LFS 指针核对。
- [analyze_source.py](analyze_source.py)：只读 AST/配置分析工具；仅为报告复现用途，不是接入实现。

以下“已核实”指源码或包元数据证据，不等于模型已运行。显存、速度、成功率、CUDA 驱动适配以及真实断点恢复均未验证。

## 3. 从入口到未弛豫结构的完整调用链

```text
mattergen-generate
  → mattergen.scripts.generate._main() / main()
    → MatterGenCheckpointInfo(local model_path 或 from_hf_hub)
    → CrystalGenerator(...)
      → generate()
        → load_sampling_config() / get_condition_loader()
        → prepare() → load_model_diffusion()
          → DiffusionLightningModule.load_from_checkpoint_and_config()
          → Hydra instantiate(cfg.lightning_module) + load_state_dict()
        → GuidedPredictorCorrector.from_pl_module(...)
        → draw_samples_from_sampler()
          → sample() 或 sample_with_record()
          → _sample_prior() → _denoise()
            → DiffusionModule.score_fn()
              → GemNetTDenoiser / GemNetTAdapter
              → GemNetT / GemNetTCtrl + 周期邻接图
            → corrector 更新，再 predictor 更新
          → 最后一步 mean → structure_from_model_output()
            → get_crystals_list() → make_structure()
          → 可选保存 CIF zip / extxyz / 去噪轨迹
        → 返回 list[Structure]
```

### 3.1 算法：联合扩散，而不是模板替换

基础模型同时处理三个场：元素类别 `atomic_numbers`、周期分数坐标 `pos` 和晶胞矩阵 `cell`。元素使用离散 D3PM；位置使用考虑周期边界的 wrapped diffusion；晶胞使用专门的 lattice diffusion。GemNet 图网络根据当前噪声状态和时间预测更新所需的分数/类别输出。[M06][M07][M08][M10]

默认采样配置设置 `N=1000`，位置/晶胞使用 Langevin corrector 和 ancestral predictor，元素使用 D3PM ancestral predictor；每个噪声级先 corrector、后 predictor。**这里的 1000 是去噪采样步数，不能与 CryoX 的 AP 优化步数、fmax 或候选数量混为一谈。** 有离散扩散时，采样器还检查模型的离散步数与 N 一致；不应把任意减少 N 当成无风险的运行参数。[M06][M08]

### 3.2 模型加载与外部资源

`main()` 接受互斥的 `pretrained_name` 或 `model_path`。命名模型通过 `from_hf_hub()` 获取 `config.yaml` 和 `checkpoints/last.ckpt`，会访问网络；本地路径通过 `MatterGenCheckpointInfo` 读取本地配置和选定 checkpoint。`load_model_diffusion()` 只实例化 `cfg.lightning_module` 子树，不会启动 Trainer。[M01][M04][M05][M11]

建议 CryoX 的普通生成任务只使用固定、本地可读的模型目录，不在任务运行时调用 `from_hf_hub()`。至少固定：

```text
EXTERNAL_MODEL_DIR/
  config.yaml
  checkpoints/last.ckpt
```

此外保留代码包中的 `sampling_conf/*.yaml`、`common/gemnet/gemnet-dT.json` 和实际 checkpoint 引用的配置/常量资源。`resolve_scale_file()` 对历史内部绝对路径有特定替换规则：若该资源确实被模型配置使用，裁剪后不能丢失对应 JSON。[M04][M08][M15]

不需要模板库、训练集、参考凸包数据库或 MatterSim 权重来执行生成本身。checkpoint 配置保留 `data_module`/`trainer` 内容，不代表这些对象都会在推理时实例化。训练和评估所需的大型数据不应随 CryoX 分发。

### 3.3 条件、数量与设备控制

| 参数/入口 | 实际作用与限制 |
|---|---|
| `batch_size × num_batches` | 高层 API 的请求样本数；不是“直到得到 N 个稳定/有效结构” |
| `num_atoms_distribution='ALEX_MP_20'` | 非固定组成时从内置 1–20 原子分布抽样；不需要加载训练数据 |
| `properties_to_condition_on` | 属性字典；只能使用当前模型确实训练过的条件字段 |
| `diffusion_guidance_factor` | classifier-free guidance；0 为无条件分支，1 为条件分支，其他值混合两者输出，不保证精确满足条件 |
| `target_compositions_dict` | 固定元素和逐元素原子数量；需 CSP 模型与 `sampling_config_name='csp'` |
| 多个 target composition | 代码按 `batch_size*num_batches // composition数量` 分配每种组成的数量，有整除截断；CryoX 宜一次只处理一个 formula |
| `record_trajectories` | 默认 True；CryoX 首期应关闭，避免保存所有中间去噪样本 |
| `seed` | 重置 Python/NumPy/PyTorch 随机数；不保证不同软硬件或 CUDA 运算间逐位一致 |
| 设备 | `get_device()` 自动选择 CUDA → MPS → CPU；高层生成入口没有等同 CryoX `--device` 的显式设备参数 |

来源：[M02][M03][M06][M09][M16][M17][M32]。若绕过 CLI 直接创建 `CrystalGenerator`，还需核对 CLI 注入的 `element_mask_func` override；否则不能声称调用行为与 `mattergen-generate` 一致。[M01]

### 3.4 输出状态：未弛豫，不含能量优化

`draw_samples_from_sampler()` 取最后一步 **mean**，把晶胞转换为长度/角度，按每个晶体的原子数拆分并调用 `Structure(...)`。这条调用链没有调用 MatterSim、ASE FIRE/BFGS 或 DFT，也没有能量/力收敛条件。Langevin corrector 是扩散采样步骤，不是额外物理弛豫。[M02][M05][M06]

`generate()` 返回 `list[pymatgen.Structure]`，可通过 `AseAtomsAdaptor.get_atoms()` 转换成 ASE Atoms。高层 API 同时把结果写入 `output_dir`，直接调用时应预先创建该私有目录。若确实不需要上游 CIF/extxyz，可使用低层 `draw_samples_from_sampler(output_path=None)` 返回结构；这是可选适配，不需要改采样算法。去噪轨迹不是物理优化轨迹。[M02][M05]

MatterGen 的 `scripts/evaluate.py` 是另一条入口，默认 `relax=True`，会进入其评估/弛豫流程。接入生成器时不要调用它。[M18]

## 4. 与 formula 工作流的关键语义边界

### 4.1 基础材料生成 ≠ 固定 formula CSP

源码在 `CrystalGenerator.__post_init__()` 检查：传入固定组成时，模型的原子类型 loss 权重应为零，且没有原子类型离散 corruption；采样配置也不能含 `atomic_numbers` predictor/corrector。基础 checkpoint 明确包含原子类型 corruption 和非零权重，不能通过该检查。官方提供独立的 CSP 训练/采样配置，但审查的 checkpoint 列表没有 CSP 专用模型。[M03][M08][M10][M13][M26][M27][M28]

补充边界：`generate(target_compositions_dict=...)` 可以在构造之后传入目标，构造期检查不会因此重跑。**这不构成基础权重支持 CSP 的证据**。CryoX 适配器应在采样前显式检查模型/采样配置，不能依赖可被 `python -O` 关闭的断言，更不能利用此入口绕过科学约束。

可行路径：

1. 用户提供来源和配置均可验证的 CSP 权重 → 直接按目标组成采样，是最符合现有 formula 工作流的方案。
2. 只有基础/chemical-system 权重 → 可做独立候选探索，再检查实际组成；按目标比例筛选只是拒绝采样，不保证 N 个目标结构，成本/成功率未知。不能将错组成候选提交到目标 formula 名下。
3. 原子类型 inpainting 或将基础模型临时改成固定元素采样 → 可能的研究方向，但不是本次已验证能力；需要单独科学验证，不作为最小接入方案。

本次没有发现合适的固定组成权重，不表示外界不存在，只表示**不能依据当前官方资源宣布该前提已经满足**。不以重新训练解决本次分析的边界问题。

### 4.2 formula 不完全决定晶胞原子数

例如 `SrTiO3` 可以指定一组 5 个原子，也可能需要 2 个 formula units 共 10 个原子。`create_chem_graph_from_composition()` 直接按输入字典计数构建原子列表，不自动选择 Z、原胞或超胞。首期需明确每种组成的原子数策略，例如显式 `formula_units`，并把有效计数保存在 Generator 配置，而非从 MP 参考结构在线推断。[M19]

模型卡说明其训练/评估范围为晶胞内最多 20 个原子，并对元素范围有约束；这属于模型适用范围，不应谎称底层 Python 结构构造函数自动执行完整限制。适配器应在实际采样前检查、报告超范围任务。大晶胞公式和 TCSP 支持的全部元素不能默认认为 MatterGen 也支持。[M20]

## 5. 最少要保留什么：按概念与当前代码分别回答

### 5.1 无需重新实现的推理组成

| 层 | 核心文件/目录与职责 | 裁剪判断 |
|---|---|---|
| API/采样编排 | `generator.py`、checkpoint/structure 工具 | 可删 CLI Fire 层；保留等价的配置与元素屏蔽行为 |
| 图与条件输入 | `common/data/{chemgraph,collate,condition_factory,num_atoms_distribution,types,transform}.py` | ChemGraph/PyG batch 必须；非固定组成需要原子数输入；固定组成需要组成构建 |
| 网络 | `denoiser.py`、`common/gemnet/`、周期邻接/晶格工具 | 核心；结构和 state_dict 名称必须与权重匹配 |
| 属性条件 | `property_embeddings.py`；适配权重另需 `adapter.py`、`gemnet_ctrl.py` | 当前默认采样配置也引用条件嵌入切换；不能简单删除所有条件代码 |
| 扩散引擎 | `diffusion/{sampling,corruption,wrapped,d3pm,data,score_models}`、`common/diffusion/` | 联合生成需要离散/连续部分；CSP 理论上不执行元素扩散，但现有导入仍涉及部分 D3PM |
| 目标参数化 | `diffusion_module.py`、`model_target.py`、`model_utils.py`、`common/loss.py` 及关联 loss 文件 | 推理 score 的转换仍依赖 loss 提供的 model_targets，不能仅因命名“loss/training”就删掉 |
| 装配/加载 | `diffusion/lightning_module.py`、Hydra、OmegaConf | 原样 API 需要 Lightning 类，但不需要运行 Trainer；移除它是额外加载器改写 |
| 外部权重/资源 | 本地 ckpt + config；采样 YAML；GemNet JSON；常量 | 不需要随 CryoX 分发，但须显式定位、校验、固定版本 |
| 结构桥接 | pymatgen/ASE；CryoX 已有 CELL 导出 | 只需结构，不需生成器内部 metadata |

证据：[M02][M04][M06][M07][M08][M11][M12][M15][M21][M22]。

### 5.2 实际静态闭包：75 个文件、11,260 行

从 `mattergen.generator` 出发，加入基础/chemical-system checkpoint **实际实例化的 lightning_module 子树**及 default/csp 采样 YAML 的 Hydra `_target_`，递归解析 Python import，得到 **75 个 Python 文件、11,260 行（包括空行/注释）**。完整清单与 SHA-256 见附属 JSON。

这是**保守的源码依赖闭包，不是经运行验证的最小发布包，也不是全部实际执行的代码**：AST 包含函数内/条件分支导入，所选配置覆盖多条路径；动态 import、第三方的传递导入及二进制 ABI 也不由此穷尽。不能以该数字承诺“复制这 75 个文件就一定能跑”。

尤其需要保留/处理的间接依赖：

- `condition_factory.py` 导入 `dataset.py` 的 `NumAtomsCrystalDataset`。不使用训练集，不等于可以把整个 dataset.py 删除。
- `MaterialsLoss` 导入 `diffusion/training/field_loss.py`；`DiffusionModule` 从 loss 对象提取 score 目标。删掉 training 目录会破坏未改造 API 的导入。
- `common/data/types.py` 直接导入 `emmet.core.material.PropertyOrigin`；当前代码即使不输出属性 provenance，也会遇到该导入。
- GemNet 直接需要 `torch_scatter`、`torch_sparse`，基函数需要 SciPy/SymPy；只保留纯 PyTorch 不足。[M12][M15][M21][M22][M23][M25]

### 5.3 可以排除哪些“流程”

可以不调用/不随自建推理分发包含的功能：训练/微调 CLI、训练 Trainer 配置与日志器、原始训练数据和 cache、`evaluation/`、MatterSim 弛豫、参考数据库和 convex-hull 分析、notebooks/benchmark/绘图、轨迹存储。PyPI 完整包把这些相关依赖混在一个 dependencies 列表里；**不执行某个流程，并不会让 pip 自动不安装其声明依赖。**

若选择内部推理裁剪，可进一步整理 dataset 工具与加载器，切断不执行路径；应作为独立第二阶段工作，不能直接删除目录后宣称保留科学等价性。

## 6. 依赖与当前环境：可以共用什么，冲突在哪里

环境版本来自包元数据，不是 GPU 运行验证。

| 项目 | MatterGen 当前声明/源码 | 本地 `.Structure-search` | 判断 |
|---|---|---|---|
| Python | `>=3.10`，README 示例 3.10，含 3.12 classifier | 3.12.9 | 元数据允许 3.12；官方 uv 二进制 URL 是 cp310，不能拿来给 cp312 直接使用 |
| Linux PyTorch | `==2.2.1` | 2.9.1 | 明确版本冲突；CryoX TCSP extra 又要求 `torch>=2.6`，单环境声明交集为空 |
| PyG | `torch_geometric>=2.5` | 2.7.0 | 版本范围满足，不等于已验证张量/PyG 行为兼容 |
| scatter / sparse | GemNet 直接导入 | 未安装 / 未安装 | 阻止当前 API 正常导入；须与 Torch/CUDA/Python ABI 匹配 |
| torch_cluster | 完整包要求 | 1.6.3 | 安装元数据不证明二进制可加载；本次核心闭包没有发现直接 import 根 |
| Lightning | `pytorch-lightning==2.0.6` | 未安装 | 原样加载路径需要 |
| NumPy | `<2.0` | 2.4.4 | 明确冲突 |
| ASE | `<=3.25.0` | 3.26.0 | 明确冲突 |
| Hydra | `hydra-core==1.3.1` | 1.3.2 | 精确 pin 不满足 |
| OmegaConf | `==2.3.0` | 2.3.0 | 满足声明 |
| Monty | `==2024.7.30` | 2025.3.3 | 完整安装 pin 冲突 |
| Matplotlib | `==3.8.4` | 3.10.8 | 完整安装 pin 冲突；非核心生成计算需求 |
| pymatgen | `>=2024.6.4` | 2025.10.7 | 满足下限，API 行为仍待验证 |
| MatterSim | 完整包 `>=1.1` | 未安装 | 不应由生成适配调用；完整 pip 依赖仍会引入 |
| HF Hub / Transformers | 生成器导入 HF Hub；不使用 BERT/Transformers 去噪网络 | HF Hub 1.31.0 / Transformers 5.22.1 | 与 TCSP 的 BERTOS 路线不同；本地加载也保留 HF Hub 的模块导入依赖 |

**CUDA：** 上游 Linux Torch 索引为 cu121，uv 给 PyG 扩展的 URL 标记 `pt22cu121/cp310`；这是官方配置的编译组合线索，不是所有环境的强制 CUDA 版本，也不是本机驱动已兼容的证明。CPU 路径在 `get_device()` 与 GemNet 中存在，但没有据此完成 CPU 推理性能/算子覆盖验证。当前驱动、设备内存、host runtime 和所有扩展 ABI 未测试。[M14][M15][M16]

不建议在现有环境 `pip install mattergen` 或使用 `--no-deps` 强行绕过声明。即使只提取推理文件，也仍保留 GemNet/PyG 计算依赖，不会自动消除 ABI 或新 Torch 的 checkpoint 加载行为差异。`torch.load()` 未显式设置加载策略，迁移新 Torch 时应专项验证可信 checkpoint 的反序列化；本次没有读取权重。[M11]

## 7. 与 CryoX 的接口兼容性及真实阻点

| 当前接口 | 复用结论 | 最小必要处理 |
|---|---|---|
| `generation/registry.py` | 可注册为 `kind='candidates'`，延迟导入 | 新增 MatterGen prepare/assets 路由，不在 CLI/Slurm 加生成算法分支 |
| Generator 配置 | **当前是 YAML，非独立 JSON 配置系统** | 增加 MatterGen 的允许字段、外部路径校验；JSON 映射可被 YAML parser 读取，但现状不应描述为已有专属 JSON 机制 |
| `prepare(formula, template, workdir, config, num_structures)` | 与有限候选生成相容 | 接收单 formula、正整数 N；将 N、组成、seed 与 checkpoint 能力校验后再调用模型 |
| Structure → CELL | 已有 `tcsp/export.py:export_candidates()` | 输入包装成 `{'structure': s}` 即可，`save_metadata=False` 不读取内部 metadata；如移动为共享函数，只做一次机械提取，TCSP 可保留原导出入口 |
| freeze/records | 可复用 `.preparing → prepared.json → .prepared` | 主流程只需要 cells、资源哈希、生成数量；不消费 MatterGen 的轨迹、分数或条件 embedding metadata |
| Workflow/AP | 复用现有候选循环、AP relax、锁和 intent | 生成器只在私有准备目录输出，不自行写公开 generation 或结果 JSON |
| 中断恢复 | 冻结完成后直接复用候选 | 未完成准备会重跑；不承诺从某个扩散 timestep 恢复，不新增采样状态机 |
| 资源哈希 | 已有 `generator_assets()` 和前后检查 | 固定 ckpt、有效配置、采样配置、所用资源文件；桥接脚本/上游版本及环境标识也需明确记录 |
| GPU/并发 | 现有检查主要基于 relaxation config | MatterGen GPU 与 AP backend/device 不能混为一谈；首期单 worker、显式 Slurm GPU 请求，不引入 GPU 调度器 |

源码：[C01]–[C09]。存在两个不能忽略的现有局部耦合：

1. `workflow.prepare_run()` 目前对所有 `kind='candidates'` 注入 `topn=10`，并把候选型生成器的 `--topn` 认作 TCSP。新接入不能照搬导致 MatterGen 收到 TCSP 配置。应把 topn 的适用范围/默认处理收回 Generator 配置校验层，Workflow 仅透传共有计数/已校验配置；不引入通用插件框架。
2. AP 的 prepare 命令固定使用 `sys.executable -m cryoxplorer.generation.worker`。因此“把 MatterGen 单独装进另一个环境”本身不够：MatterGen adapter 必须显式调用配置中的外部解释器与小型桥接脚本，该脚本在外部环境调用 Python API。两个环境间通过候选文件交流，不直接传 Python/pickle 对象。

**metadata 边界：** 模型的去噪轨迹/预测分数是可选附件；`config_hash`、模型与输入文件哈希、候选冻结清单是已有复现/恢复所需的 provenance，不属于要求主流程消费 MatterGen 内部 metadata。可完全不输出后者，同时保留前者。

## 8. 两种集成方案比较

| 维度 | A1：同环境外部包 API | A2：独立环境外部 API（推荐） | B：内部提取推理模块 |
|---|---|---|---|
| 生成调用 | 直接导入 `CrystalGenerator` | adapter 调外部 Python；桥接内部调用同一 API | CryoX 内部推理对象 |
| CryoX 改动 | 小 adapter + 配置/registry | 同左，增加明确的解释器/桥接文件协议 | adapter 之外还需维护上游依赖切片和可能的新加载器 |
| 当前兼容性 | 与当前 Torch/NumPy 等声明冲突 | 与 CryoX/AP 环境隔离，仍需安装验证 | 除非验证移植，核心 Torch/PyG 冲突依然存在 |
| 安装复杂度 | 看似一条 pip，但会拉入非推理依赖并改动现有环境 | 用户多准备一个环境，版本边界清楚 | 推理依赖可减少，但 wheel/ABI 和裁剪包维护转嫁到本项目 |
| 训练/评估 | 不执行，但完整包声明仍安装 | 同左；可先接受外部环境的冗余，避免改上游 | 可排除业务流程；保留间接必要的 loss/dataset/Lightning 或改造其耦合 |
| 科学/维护风险 | 上游 API 与本地版本漂移 | 固定 commit，文件边界相对稳定 | checkpoint 键、配置目标、score 参数化、图构建均由本项目负责回归 |
| 模型资源 | 本地独立目录 | 同左，两个环境都可只读访问 | 同左，权重不能随意替换成不同网络结构 |
| 固定 formula 问题 | 都需 CSP 权重前提 | 都需 CSP 权重前提 | 复制代码不会创造 CSP 权重能力 |

方案 A 的含义是复用上游推理 API，不必复用上游命令行。A2 是进程环境隔离，不是新增执行器、调度器或 Workflow。桥接仅负责一次调用、返回结构文件和退出码；超时/取消仍由现有有界准备进程管理。桥接子进程不能另建脱离父进程管理的后台 session；须测试终止整个进程树。

方案 B 可分两级：

- **B1 保守裁剪：** 保留上游命名空间、Lightning/Hydra 和必要关联模块，只移除不用的训练/评估发布物；可减少非推理依赖，但不是几个文件的 TCSP 式提取。
- **B2 深度裁剪：** 新建纯推理加载器，直接实例化网络/扩散对象和 score 参数化，切断 loss/Lightning/dataset 耦合；同时重写配置目标、state_dict 前缀等。技术上可能，但必须以同权重、同输入噪声的原始 API 为基准逐层验证，已经超出最小接入，不推荐首期。

### 许可证与资源归属

上游根 `LICENSE` 与 `MODEL_CARD.md` 声明 MIT，但推理文件也保留 Google Research D3PM/score-SDE、Facebook/OCP/GemNet、CDVAE 等来源说明，D3PM 内含原 Apache-2.0 notice。采用 B 时须逐文件保留适用版权与通知，并检查实际依赖许可；不能把所有来源改署为 CryoX，也不能以根 MIT 文件取代全部嵌入声明。外部权重与数据资源按其具体发布条款记录，本次不对任意第三方权重作授权结论。[M20][M24][M29][M30]

## 9. 推荐方案的最小边界合同（设计，尚未实现）

```text
CryoX formula worker
  → 现有 bounded preparation child
    → mattergen.prepare adapter
      → EXTERNAL_PYTHON bridge.py
        → 本地 checkpoint + CrystalGenerator Python API
        → 未弛豫结构，写私有 staging 文件
      → 校验：数量、组成、有限坐标/晶格、周期性、几何有效性
      → 复用 Structure → CELL 导出
      → 返回 kind/cells/resource_sha256/generated_count
    → 现有 prepared.json 原子冻结
  → 现有 Workflow：GENERATED 或 AP relax
  → Records / match / select
```

配置建议仍沿用现有 YAML 装载习惯；桥接进程的临时请求文件可以是 JSON。第一版字段限于 `python_executable`、固定的本地模型路径/epoch、采样配置路径/名称、生成设备策略、batch size、seed、formula_units、允许的条件属性、可选 metadata 开关。有效配置最终冻结到现有 run spec，不要新增一套任务状态。

必须保留的具体约束：

- 只接受适用 CSP 权重的固定 formula 路线，或在配置中明确拒绝当前不支持的模式；不在模型内部 metadata 中查任务 formula。
- `num_structures=N` 对 MatterGen 表示 N 个请求候选；不是 TCSP 的“全候选池”模式。首期要求显式 N，拒绝将缺省 None 理解为无限生成。高层 B×K 不整除 N 时，允许至多多采 B−1 个并确定性截取，配置中记录有效 B/K；不把截断/无效样本伪装成 N 个有效输出。
- 一次调用一个组成，保持当前 formula writer 锁。未弛豫输出组成必须在 adapter 阶段检查；当前纯生成提交分支并不执行弛豫 RES 的组成校验，不能指望其自动兜底。
- `model_path` 是独立、可信、本地资源；禁止任务过程中自动下载或选择未固定的“最新”权重。确认真实 ckpt 不是 Git LFS 指针。
- 直接使用高层 API 时创建私有输出目录，关闭轨迹，复现入口的必要 mask override。输出中的 CIF/xyz 是临时桥接格式，公开结果仍只有现有 CELL 布局。
- 外部解释器与上游版本必须明确；生成设备策略与 AP relaxation device 分开，不修改后者语义。若要求 CPU，可用受控子进程可见设备设置并验证实际选择；不以 CryoX 的 CPU 默认冒充 MatterGen 也会自动只用 CPU。
- 只记录/校验主流程已有的输入与资源身份；无需传递 sampler 内部 metadata。坏结构、错组成、模型不适配和子进程错误全部显式报告，不空列表返回成功。

示意的 Python API 组合（不是已验证可执行示例）：

```python
info = MatterGenCheckpointInfo(model_path=local_model_dir, load_epoch="last", config_overrides=validated_overrides)
generator = CrystalGenerator(
    checkpoint_info=info,
    target_compositions_dict=[integer_atom_counts],  # 必须是兼容 CSP 的 checkpoint
    sampling_config_name="csp",
    batch_size=B, num_batches=K,
    record_trajectories=False,
    seed=seed,
)
structures = generator.generate(output_dir=private_output_directory)
```

上述 `integer_atom_counts`、`validated_overrides`、目录创建、数量处理及设备隔离都由 adapter 校验；不能把此片段用于基础模型并绕过 CSP 检查。

## 10. 最小修改范围与分阶段实施计划

**阶段 0：先确认能力和资源，暂不实施。** 确定是否已有可用 CSP checkpoint、元素/原子数范围、formula_units 策略；确认将来实际实施的 checkout。若只有基础权重，明确只能探索生成/拒绝采样，不能承诺支持原有 formula benchmark。用户确认选项和安装环境后再进行依赖/模型准备。

**阶段 1：独立推理基线。** 在获准的独立环境安装固定上游版本与匹配的 Torch/PyG 二进制；使用用户提供的本地模型，先完成一条最小 API 调用，确认输出是未弛豫 Structure，关闭 MatterGen evaluate/MatterSim 路径，验证网络断开仍可执行。这个阶段不碰 CryoX 调度内核。

**阶段 2：接入候选边界。**

| 文件范围 | 预期最小变更 |
|---|---|
| 新 `generation/mattergen/` | prepare、外部 API bridge、资源路径与能力校验；不用复制网络/扩散算法 |
| `generation/registry.py` | lazy 注册 candidates 与资源哈希；AIRSS/TCSP 行为不变 |
| `config/generators.py`、新 Generator YAML | 增加 MatterGen 字段校验；把 TCSP 专属 topn 规则集中在配置层 |
| `workflow.py` | 仅去除 candidates 等于 TCSP/topn 的准备期假设；formula loop、AP、冻结和发布逻辑不重构 |
| CELL exporter | 优先直接复用现函数；需要中立路径时仅机械共享化，不再写第二份 ASE/CELL 实现 |
| 测试/文档 | 增加配置、外部 fake generator、CSP 不兼容拒绝、数量、失败/恢复及来源说明 |
| 不应修改 | 网络算法、AP 弛豫算法、匹配算法、Records schema、候选命名规则、现有实验数据 |

对 Slurm 和本地执行只做**必要的资源前置校验**：MatterGen 生成 GPU 需求当前不会自动触发现有 relaxation CUDA 检查。首期强制/校验 workers=1、显式 GPU 请求；若必须触及 executor，仅加有来源依据的资源校验，不加入算法分支或新调度器。不把这个已发现的缺口假装成现有代码已经处理。

**阶段 3：验收与恢复。** 先使用不安装 MatterGen 的 fake 外部解释器/生成器在临时目录验证合同，再 opt-in 执行一到数个真实候选：

- formula→整数原子列表与 Z；超范围/无 CSP 权重在创建候选前报错。
- CELL 往返保持物种、晶格和坐标；无 metadata 时全流程完整。
- 数量 N/B/K、不整除、空输出/坏结构/错组成、异常和超时都能准确报告。
- SIGTERM 清理外部进程；未冻结准备允许重跑，冻结后恢复不重新采样；hash 变化拒绝执行。
- 全程禁止网络、LFS 指针误用、checkpoint/config 改动、部分输出不得进入公开目录。
- 原 AIRSS/TCSP 的生成、AP relax、replay、匹配、Slurm 及锁/intent/终态回归。
- 单 GPU/CPU 设备与环境边界验证；多 GPU 映射不在首期范围。

**阶段 4（可选）：是否值得 B。** 只有 API 基线和真实需求已证明 A2 不足，再按固定 checkpoint 的实际推理闭包做裁剪，以中间张量和最终候选对照验证。不能把静态清单当作已经完成的提取包。

## 11. 最终决策与未验证项

| 问题 | 有证据的回答 |
|---|---|
| 能否独立于 MatterGen CLI 生成？ | 可以；`CrystalGenerator` API 已存在，返回 Structure |
| 能否完全不执行训练/评估/弛豫？ | 可以；生成链没有调用这些流程 |
| 能否原样删除所有训练/数据模块？ | 不可以；现有装配/导入依赖 Lightning、loss 与少量 data/training 工具 |
| 能否不分发模型、完全离线运行？ | 本地权重/配置路线在源码上可行；实际离线推理未验证 |
| 能否像 TCSP 一样接候选冻结接口？ | 可以设计适配；必须先满足固定 formula 权重前提及环境隔离 |
| 能否用官方基础权重直接准确指定 formula？ | 当前源码要求 CSP 训练配置；审查的公开 checkpoint 不满足，不能宣称支持 |
| 现在应该做什么？ | 先确认 CSP 权重与目标模式；选择 A2 做最小验证，暂不 vendor 推理引擎 |

本次仅下载不含 LFS 内容的源码、做 AST/配置和依赖元数据检查、保存报告证据。未安装包、未下载模型/训练数据、未运行 MatterGen、未提交 Slurm、未进行生成/弛豫或性能测试。尚无实测的生成质量、有效率、显存占用和吞吐结论。现有 dirty worktree 全部保留；本次业务代码零修改。

## 12. 固定版本源码索引

以下上游链接全部固定到同一 commit，行号以此次源码为准；CryoX 链接保留指向原始审查工作树，其内容哈希另见 source-audit.json。

| 索引 | 文件、起始行与用途 |
|---|---|
| [M01] | `mattergen/scripts/generate.py:16` — CLI/Python 入口、checkpoint、mask override |
| [M02] | `mattergen/generator.py:47` — 采样编排、结构构建与 Python API |
| [M03] | `mattergen/generator.py:219` — CSP 能力检查、采样配置、模型准备与 generate |
| [M04] | `mattergen/common/utils/data_classes.py:49` — checkpoint 本地/HF 资源解析与配置 |
| [M05] | `mattergen/common/utils/eval_utils.py:32` — Structure 构建、模型加载与输出 |
| [M06] | `mattergen/diffusion/sampling/pc_sampler.py:25` — 先验、predictor/corrector、mean 输出 |
| [M07] | `mattergen/denoiser.py:170` — GemNetTDenoiser 模型前向 |
| [M08] | `mattergen/sampling_conf/default.yaml:1` — 默认采样配置；同目录 csp.yaml 排除原子类型更新 |
| [M09] | `mattergen/common/data/condition_factory.py:29` — 原子数/固定组成 condition loader |
| [M10] | `checkpoints/mattergen_base/config.yaml:61` — 基础权重的模型配置与原子类型扩散/loss |
| [M11] | `mattergen/diffusion/lightning_module.py:99` — load_from_checkpoint_and_config |
| [M12] | `mattergen/diffusion/diffusion_module.py:24` — loss.model_targets 与推理 score 的耦合 |
| [M13] | `README.md:300` — CSP 专门模式说明；同文列出发布模型 |
| [M14] | `pyproject.toml:28` — Python、依赖、CUDA/PyG wheel 与安装入口 |
| [M15] | `mattergen/common/gemnet/gemnet.py:14` — GemNet 导入、scaling JSON、PyG 稀疏计算 |
| [M16] | `mattergen/common/utils/globals.py:19` — 设备自动选择、资源根与 OmegaConf resolver |
| [M17] | `mattergen/common/data/num_atoms_distribution.py:4` — 内置 1–20 原子数分布 |
| [M18] | `mattergen/scripts/evaluate.py:23` — 独立评估入口默认 relax=True |
| [M19] | `mattergen/common/utils/data_utils.py:389` — 组成字典构建固定原子列表 |
| [M20] | `MODEL_CARD.md:1` — 模型 MIT 声明、适用范围与数据来源 |
| [M21] | `mattergen/common/loss.py:7` — 训练命名模块在现有对象实例化中的依赖 |
| [M22] | `mattergen/common/data/dataset.py:251` — NumAtomsCrystalDataset 与完整 dataset 模块耦合 |
| [M23] | `mattergen/common/gemnet/layers/basis_utils.py:1` — SciPy/SymPy 基函数及原始版权 |
| [M24] | `mattergen/diffusion/d3pm/d3pm.py:1` — D3PM 原始 Apache notice 与上游改编声明 |
| [M25] | `mattergen/common/data/types.py:9` — emmet 类型导入 |
| [M26] | `mattergen/sampling_conf/csp.yaml:1` — CSP sampler 无 atomic_numbers predictor/corrector |
| [M27] | `mattergen/conf/lightning_module/diffusion_module/csp.yaml:1` — CSP loss 配置 |
| [M28] | `mattergen/conf/lightning_module/diffusion_module/corruption/csp.yaml:1` — CSP corruption 配置 |
| [M29] | `LICENSE:1` — Microsoft MIT notice |
| [M30] | `NOTICE:1` — 上游第三方通知集合 |
| [M31] | `mattergen/adapter.py:20` — 属性条件 GemNetTAdapter |
| [M32] | `mattergen/diffusion/sampling/classifier_free_guidance.py:46` — 条件/无条件 score 组合 |
| [C01] | `src/cryoxplorer/generation/registry.py:4` — registry、kind、assets 与 lazy preparation |
| [C02] | `src/cryoxplorer/generation/frozen.py:12` — 候选冻结、校验与中断恢复 |
| [C03] | `src/cryoxplorer/generation/worker.py:11` — prepare 边界、可选 metadata、原子 prepared.json |
| [C04] | `src/cryoxplorer/config/generators.py:30` — 当前 YAML 校验及允许的生成器 |
| [C05] | `src/cryoxplorer/generation/tcsp/export.py:12` — 可关闭 metadata 的 Structure→CELL 与往返校验 |
| [C06] | `src/cryoxplorer/workflow.py:51` — prepare_run 的 kind/topn 与资源处理 |
| [C07] | `src/cryoxplorer/ap.py:61` — 统一准备子进程命令与有界执行 |
| [C08] | `src/cryoxplorer/slurm/execution.py:42` — Slurm 资源检查依据 relaxation config |
| [C09] | `src/cryoxplorer/workflow.py:224` — 纯生成/弛豫组成检查边界；418 起候选准备 |
| [C10] | `src/cryoxplorer/generation/tcsp/preparation.py:15` — 现有 TCSP prepare 返回合同 |
| [C11] | `src/cryoxplorer/inputs.py:9` — formula/CSV 与原式保留 |
| [C12] | `pyproject.toml:6` — CryoX Python 与 TCSP torch>=2.6 声明 |

[M01]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/scripts/generate.py#L16
[M02]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/generator.py#L47
[M03]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/generator.py#L219
[M04]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/utils/data_classes.py#L49
[M05]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/utils/eval_utils.py#L32
[M06]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/diffusion/sampling/pc_sampler.py#L25
[M07]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/denoiser.py#L170
[M08]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/sampling_conf/default.yaml#L1
[M09]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/data/condition_factory.py#L29
[M10]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/checkpoints/mattergen_base/config.yaml#L61
[M11]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/diffusion/lightning_module.py#L99
[M12]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/diffusion/diffusion_module.py#L24
[M13]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/README.md#L300
[M14]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/pyproject.toml#L28
[M15]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/gemnet/gemnet.py#L14
[M16]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/utils/globals.py#L19
[M17]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/data/num_atoms_distribution.py#L4
[M18]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/scripts/evaluate.py#L23
[M19]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/utils/data_utils.py#L389
[M20]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/MODEL_CARD.md#L1
[M21]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/loss.py#L7
[M22]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/data/dataset.py#L251
[M23]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/gemnet/layers/basis_utils.py#L1
[M24]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/diffusion/d3pm/d3pm.py#L1
[M25]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/data/types.py#L9
[M26]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/sampling_conf/csp.yaml#L1
[M27]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/conf/lightning_module/diffusion_module/csp.yaml#L1
[M28]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/conf/lightning_module/diffusion_module/corruption/csp.yaml#L1
[M29]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/LICENSE#L1
[M30]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/NOTICE#L1
[M31]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/adapter.py#L20
[M32]: https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/diffusion/sampling/classifier_free_guidance.py#L46
[C01]: /home/taokuijun/airss-benchmark/src/cryoxplorer/generation/registry.py#L4
[C02]: /home/taokuijun/airss-benchmark/src/cryoxplorer/generation/frozen.py#L12
[C03]: /home/taokuijun/airss-benchmark/src/cryoxplorer/generation/worker.py#L11
[C04]: /home/taokuijun/airss-benchmark/src/cryoxplorer/config/generators.py#L30
[C05]: /home/taokuijun/airss-benchmark/src/cryoxplorer/generation/tcsp/export.py#L12
[C06]: /home/taokuijun/airss-benchmark/src/cryoxplorer/workflow.py#L51
[C07]: /home/taokuijun/airss-benchmark/src/cryoxplorer/ap.py#L61
[C08]: /home/taokuijun/airss-benchmark/src/cryoxplorer/slurm/execution.py#L42
[C09]: /home/taokuijun/airss-benchmark/src/cryoxplorer/workflow.py#L224
[C10]: /home/taokuijun/airss-benchmark/src/cryoxplorer/generation/tcsp/preparation.py#L15
[C11]: /home/taokuijun/airss-benchmark/src/cryoxplorer/inputs.py#L9
[C12]: /home/taokuijun/airss-benchmark/pyproject.toml#L6

## 13. 本次只读验证结果与复现

- 固定 MatterGen commit，并核对其 `pyproject.toml` 声明版本；9 个 checkpoint 均为 LFS 指针，未读取权重。
- AST/配置清单生成成功：75 个 Python 文件、11,260 行；扫描源码有一条无效转义序列 SyntaxWarning，
  不影响 AST 清单生成，也没有执行该模块。该检查不等于运行时依赖闭包验证。
- 44 个上游/本地引用文件及起始行均存在；所有报告本地链接可解析。
- CryoX 相关 11 个文件的 SHA-256 在报告生成前后核对一致；没有修改既有业务代码或实验数据。
- 未运行模型/业务单元测试：本次没有业务实现变更，也没有安装 MatterGen 推理所需完整环境。

复现静态清单时先用禁用 LFS smudge 的方式检出上文 commit，再将 `analyze_source.py` 中的 `root`
设为实际源码路径，使用已有 PyYAML 的 Python 运行即可。它只解析源码和 YAML，不导入 MatterGen；
结果写入 `/tmp/mattergen-static-inventory.json`。环境快照来自标准库 `importlib.metadata`，不能替代
之后的依赖解析、算子加载和真实小样本推理验证。
