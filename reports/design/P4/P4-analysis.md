# CryoXplorer P4-A · 三个 Generator 的接入可行性分析

核查日期 2026-11-18。CryoXplorer 基线为 `82c7fdeb7fad3717b6c9741215f7c8a7d32afb60`。本文用 **源码核对** 表示读过实际执行代码和相应可见配置，用 **实跑** 表示本次确实执行，用 **待验证** 标记缺少运行结果或原始资产的结论。上游版本和资产清单来自官方发布渠道。试验在临时目录完成。

## 实施结论

| 项目 | 首期范围和难度 | 实施条件 |
| --- | --- | --- |
| PyXtal | 固定组成、指定空间群的三维原子晶体，低 | **具备实施条件**。用发布版实跑 3 个结构并独立验证空间群，3 个都能经现有 CELL 导出器读回。正式接入时仍需选择依赖交付方式及获准安装。 |
| MatterGen | `unconditional`，随后 `chemical_system`，中 | **架构可接，真实推理条件未就绪**。需要匹配的独立环境和实际权重，建议在一张已分配的 CUDA GPU 上先做小样本。公式模式有源码入口，公开模型清单没有对应固定组成权重。 |
| CrystalFlow | 先固定组成 CSP，之后再考虑 DNG，较高 | **架构可接，实施验收有前置条件**。需要固定模型目录及兼容源码、补齐独立环境、确认所选权重授权并实跑。DNG 的输出可进入 schema 4，但应单独验收。 |

三者都能以 P1 的有限候选方式交付 CELL。最小接入可复用现有 Workflow、Records、AP 和 Slurm 核心。PyXtal 和 CrystalFlow CSP 回答“给定配比，原子怎样排布”。MatterGen 基础模型和 CrystalFlow DNG 还能决定“每个位置是什么元素”，一批结构可能包含不同化学式，适合使用 P2 的独立任务 ID。

## 1. 版本、出处与授权

| 项目 | 官方版本和本次源码依据 | 论文 |
| --- | --- | --- |
| [PyXtal](https://github.com/MaterSim/PyXtal) | [PyPI 1.1.5](https://pypi.org/project/pyxtal/1.1.5/) / [GitHub v1.1.5](https://github.com/MaterSim/PyXtal/releases/tag/v1.1.5)，tag 提交 `65d4872dbf39bb40a8fbfdb0aaa468e758b49799`。默认分支头 `653fcfd049c2e4c06004cee70885b2d9e6b13faf`。生成验证使用 1.1.5 官方 wheel，已与 PyPI SHA256 核对。 | Fredericks、Parrish、Sayre、Zhu，*PyXtal: A Python library for crystal structure generation and symmetry analysis*，CPC 261, 107810 (2021)。[DOI](https://doi.org/10.1016/j.cpc.2020.107810) |
| [MatterGen](https://github.com/microsoft/mattergen) | [PyPI 1.0.3](https://pypi.org/project/mattergen/1.0.3/) / [GitHub v1.0.3](https://github.com/microsoft/mattergen/releases/tag/v1.0.3)，tag 提交 `842ffe735f7d06cec89d56aa23d9f001e1124b30`。本次源码副本与默认分支头同为 `92423660a8bd70e83679086e88f88596d484dc16`，其包版本也为 1.0.3。本文源码链接指向该提交，部署时仍应固定 tag 或 SHA。 | Zeni、Pinsler、Zügner 等，*A generative model for inorganic materials design*，Nature 639, 624–632 (2025)。[DOI](https://doi.org/10.1038/s41586-025-08628-5) |
| [CrystalFlow](https://github.com/ixsluo/CrystalFlow) | 最新源代码 tag `v1.0.1` 和默认分支头均为 `9c25ff0245d787efd87c9d1d797a8968443608cc`，是本次源码依据。带权重的 [GitHub Release v1.0.0-alpha.1](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1) 指向 `d77d6d0ac870d9bab5245276e9b60e569a6b50d8`。源码 tag 与权重 release 应分别固定。 | Luo、Wang、Wang 等，*CrystalFlow: a flow-based generative model for crystalline materials*，Nature Communications 16, 9267 (2025)。[DOI](https://doi.org/10.1038/s41467-025-64364-4) |

| 项目 | 源码 | 权重与数据的使用条件 |
| --- | --- | --- |
| PyXtal | MIT。[LICENSE.txt](https://github.com/MaterSim/PyXtal/blob/v1.1.5/LICENSE.txt) | 原子模式读取 wheel 自带的 Wyckoff、Hall 和元素等查表资料，无模型权重、训练数据下载或远程服务前置要求。首期直接使用官方包，单独摘录或分发原子生成以外的附带样例数据时仍应查其来源。 |
| MatterGen | MIT，第三方组件还有各自声明。[LICENSE](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/LICENSE) | 官方模型卡明确将发布模型标为 MIT。Alexandria 和 Materials Project 来源及发布的 MP-20 为 CC BY 4.0，使用相关数据需保留归属。论文中的商业 ICSD 测试集有单独许可，官方公布了标识而未打包原结构。推理仅需权重和配置。[官方权重及模型卡](https://huggingface.co/microsoft/mattergen) · [数据声明](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16/data-release) · [论文](https://doi.org/10.1038/s41586-025-08628-5) |
| CrystalFlow | 根 LICENSE 为 MIT，含 CrystalFlow 和继承代码的两份版权声明。[LICENSE](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/LICENSE) | GitHub release 列出可下载 checkpoint，但页面和资产元数据未给权重单独的许可证。论文引用的 Zenodo `16908358` 记录标记 CC BY 4.0，API 文件清单仅有一个约 67.6 MB 的源码快照 ZIP，记录说明中列出的权重与 GitHub 的独立大 ZIP 之间的授权对应仍需核实。Figshare 论文产物明确为 CC BY 4.0。MP-20、MPTS-52 等训练/基准数据继续按各自来源条款，MP-20 有单独 CC BY 4.0 声明，MPTS-52 等完整再分发条件本次未逐文件核实。首期由使用方提供本地资产，在将某个 checkpoint 纳入项目发布物前确认授权。[GitHub 权重发布](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1) · [Zenodo 元数据](https://zenodo.org/api/records/16908358) · [Figshare 数据](https://doi.org/10.6084/m9.figshare.29978608.v3) · [MP-20 数据声明](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/data-release/mp-20/README.md) |

## 2. PyXtal · 按指定对称性直接构造

**源码核对。** 使用 `pyxtal().from_random(...)`。在三维原子模式下，入口调用 `random_crystal`，解析空间群与 Wyckoff 位置，先检查元素原子数能否按这些位置的重数分配，再随机生成晶格和坐标，通过距离容差检查后保存结果。Wyckoff 重数表示一个独立位置经对称操作展开会产生多少个等价原子。例如，NaCl 常规晶胞使用 Na 4 个、Cl 4 个。对于空间群 225，给出 Na 1 个、Cl 1 个会在配比兼容性检查中被拒绝。固定组成指晶胞内的整数原子计数，输入应明确公式单元数及常规/原胞计数约定。[from_random、to_pymatgen](https://github.com/MaterSim/PyXtal/blob/65d4872dbf39bb40a8fbfdb0aaa468e758b49799/pyxtal/__init__.py#L273-L408) · [random_crystal](https://github.com/MaterSim/PyXtal/blob/65d4872dbf39bb40a8fbfdb0aaa468e758b49799/pyxtal/crystal.py#L49-L135) · [check_compatible](https://github.com/MaterSim/PyXtal/blob/65d4872dbf39bb40a8fbfdb0aaa468e758b49799/pyxtal/symmetry.py#L1554)

- 主要输入为 `dim=3`、`group`、`species`、`numIons`、`conventional`，另有 `factor`、距离容差、指定晶格、预分配 Wyckoff 位点及 Hall 编号等。分子和低维分支也存在。首期仅接有序三维原子结构。直接 API 需要组成和对称性输入，实验者可自行定义抽样分布，库没有类似 MatterGen 的元素全空间无条件模型或物性模型。
- 一次构造至多给一个结构，`max_count` 控制一次构造内的尝试。原子分支传的是 `random_state`，签名上的 `seed` 只传给分子分支。生成多个结构时复用一个 NumPy `Generator` 或拆分确定的子种子，避免每次传同一整数种子而反复生成相同结果。遇到不兼容配比直接报错，随机搜索耗尽有 `RuntimeError`。首期应限制重试总量，并记录失败和实际产出。
- `to_pymatgen()` 返回 `Structure`，可直接喂给现有 CELL exporter，也能通过 PyXtal 或 pymatgen 写 CIF。生成调用本身不触发训练、能量计算、弛豫或评价。空间群可在输出后用 spglib 复核。上游构造使用指定群，几何上偶然出现更高对称性时严格等号可能筛掉候选，应先明确首期验收语义。
- 1.1.5 PyPI 声明 Python ≥3.9。关键依赖包括 spglib ≥2.5、pymatgen、NumPy、ASE、SciPy、pandas，完整发布依赖还包括 networkx、vasprun-xml、pyocse 等。CPU 可用，无 PyTorch、CUDA、权重要求。运行量取决于空间群和计数是否匹配、晶胞大小及拒绝重试数。[发布依赖](https://pypi.org/pypi/pyxtal/1.1.5/)

## 3. MatterGen · 从噪声恢复晶格、坐标与元素

**源码核对。** `mattergen-generate` 调用 `mattergen/scripts/generate.py:main`。入口接受本地 `model_path` 或官方 `pretrained_name`，装载 `MatterGenCheckpointInfo`，注入元素屏蔽配置，然后调用 `CrystalGenerator.generate`。后者按 checkpoint 配置加载权重，由 Hydra 选择 sampler 和条件加载器，生成候选后把分数坐标、原子序数、晶格转换为 pymatgen `Structure`。返回结构列表，同时写 `generated_crystals.extxyz` 和 ZIP 内的 `gen_*.cif`，可关闭去噪轨迹。训练、微调、MatterSim 弛豫和评价入口是独立命令，无需调用。上游完整安装声明包含 MatterSim，推理调用链本身并不运行它。[生成入口](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/scripts/generate.py#L16-L103) · [生成器与采样](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/generator.py) · [结构输出](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/utils/eval_utils.py#L107-L121)

| 模式 | 源码和发布 checkpoint 的对应关系 |
| --- | --- |
| `unconditional` | `mattergen_base`、`mp_20_base` 无条件 embedding。普通采样先从内置分布抽晶胞原子数，再生成所有原子类型、位置和晶格。首期用 `mattergen_base`。 |
| `chemical_system` | `chemical_system`、`chemical_system_energy_above_hull` 配置均含化学系统 multi-hot embedding。条件如 `Li-O` 表示允许/引导哪些元素，模型条件分支会屏蔽不允许元素。屏蔽逐原子的分类候选，无法保证每种允许元素至少出现一次或要求特定配比。若 CryoXplorer 承诺恰好是该元素集合，应核对实际元素集合并把子集记录为不满足条件。 |
| `property` / 专属约束 | `dft_band_gap`、`dft_mag_density`、`ml_bulk_modulus`、`space_group` 分别配置对应条件。联合条件使用 `dft_mag_density_hhi_score` 或 `chemical_system_energy_above_hull`，按对应模型配置接受字段。源码断言条件名确实在模型训练字段里，`diffusion_guidance_factor=0` 走无条件分支。空间群或物性引导控制生成倾向，物性命中率需要另行评估。 |
| `formula`（固定晶胞组成） | 源码接受 `target_compositions=[{"Li":2,"O":1}]`，以 `get_composition_data_loader` 注入固定原子类型。要求 CSP checkpoint 同时无原子类型去噪权重/离散损坏配置，且选用没有原子类型更新的 `sampling_config_name=csp`。已检查官方九份配置，都有原子类型损坏项和 `atomic_numbers: 1.0` 损失权重，不能走该入口。需要另有兼容的 CSP 权重，本次未找到官方发布资产。 |

依据包括 [官方九份配置](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16/checkpoints)、[组成加载器](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/data/condition_factory.py#L29-L82)、[元素屏蔽](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/denoiser.py#L49)、[采样配置](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16/mattergen/sampling_conf)。官方说明发布权重由该仓库重新训练，论文的性能结果不能直接作本地权重小样本验收线。

- 数量通常为 `batch_size × num_batches`，CSP 多组成分配使用整数除法，余数会舍弃。`seed` 同时设置 Python、NumPy、Torch 和 CUDA RNG。同一软件、硬件与批次配置下复测，CUDA 上仍可能有非确定性。依赖导入、配置/权重不兼容及采样异常会中止调用，普通生成循环没有逐候选补采机制。应以实际转换及验证成功数为准。
- 官方包基线 Python ≥3.10，源码安装示例用 3.10。审查提交的 Linux 声明固定 torch 2.2.1、Lightning 2.0.6、NumPy <2，以及 Hydra 1.3.1、PyG ≥2.5、torch_cluster/scatter/sparse 等，CUDA 轮子索引指向 cu121；还需 pymatgen、ASE、Fire、OmegaConf、Hugging Face Hub 等。源码的 `get_device` 允许 CPU 回退，兼容栈上的 CPU 全程与吞吐本次未验证。建议用一张 CUDA GPU、batch 2 起步，按显存和耗时测量再扩容。默认采样配置 `N=1000`，关闭轨迹可减少内存和磁盘；模型卡的公开训练范围到 20 原子/晶胞，并有限定元素集合。[依赖声明](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/pyproject.toml) · [设备选择](https://github.com/microsoft/mattergen/blob/92423660a8bd70e83679086e88f88596d484dc16/mattergen/common/utils/globals.py#L17) · [模型卡](https://huggingface.co/microsoft/mattergen)
- 使用经过校验的本地模型目录。当前副本的 `last.ckpt` 都是 134 字节 Git LFS 指针，其中基础模型实际标称 461,370,350 字节，化学系统模型 512,404,276 字节。LFS 指针提供可比对的 SHA256，后续需将实际权重、配置和采样配置一同固定，避免 worker 触发隐式下载。

## 4. CrystalFlow · 同一个采样器，按 checkpoint 决定是否预测元素

**源码核对。** 当前 tag 的任意组成入口是 `scripts/sample.py`。它用 `scripts/eval_utils.py:load_model(..., load_data=False)` 从本地目录读取 `hparams.yaml` 和 `.ckpt`，尝试读取 scaler 文件。随后 `SampleDataset` 从化学式构造明确的元素序列，`CSPFlow.sample` 从随机初始晶格、分数坐标开始，在指定步数内逐步更新它们。固定组成模型 `decoder.pred_type=false` 沿用输入元素，DNG 模型为 `true` 并更新元素类型。CSP 输出 `<save_path>.pt` 和 `<save_path>/{cif,vasp}/`，可选轨迹。DNG 的 `scripts/generation.py` 从内置原子数分布抽取晶胞大小，调用同类模型，将候选张量写到模型目录的 `eval_gen_<label>.pt`，可用 `extract_gen.py --task gen` 得到 CIF、POSCAR，或直接消费同一采样端点。两个入口均可跳过训练、数据集加载、弛豫和评价。旧 `sample_ode.py` 主程序明确主动抛出异常并指向 `sample.py`。[CSP 入口](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/scripts/sample.py#L279-L412) · [模型加载](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/scripts/eval_utils.py#L93-L146) · [采样循环](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/diffcsp/pl_modules/flow.py#L418-L625) · [DNG 入口](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/scripts/generation.py#L181-L295) · [停用的旧入口](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/scripts/sample_ode.py#L311-L314)

| 模式 | 源码和 release 清单提供的证据 |
| --- | --- |
| `formula` / CSP | `flow_polar.yaml` 配置 `pred_type: false`。GitHub asset 清单列出 `CSP-mp-20`、`CSP-mpts-52`；首期从 MP-20 开始。此处的“无条件”如果出现在 release 描述里，表示未加额外物性条件，元素及各原子计数仍固定。 |
| `unconditional` / DNG | `flow_polar_w_type.yaml` 配置 `pred_type: true`，与发布清单中 `DNG-mp-20` 对应。原子数出自指定先验分布，元素可变。仓库的 carbon_24 另有单元素特例。 |
| `property` | `calypso_60.yaml` 和 `mp_20_chgnet.yaml` 分别定义 pressure 和 formation_energy_per_atom 条件。release 分别列出 `CSP-mp-calypso-60` 和 `DNG-mp-20-Ef`。走 scalar embedding、训练配置和 scaler，推理需传相应 guide factor。压力数值须按对应训练资产的定义与单位解释，与 CryoXplorer 弛豫压力应各自记录。 |
| `chemical_system` | DNG 入口把条件值解析为标量，没发现元素集合条件、元素屏蔽入口或对应发布模型。外部按元素筛选已有候选可以作为独立实验，不能当成条件采样能力。 |
| 专属对称性约束 | `sample.py:parse_wyckoff` 可构造空间群、轨道操作和 anchor；模型有 `symmetrize_anchor/rotavg` 分支。需要配套模型和适用的输入张量，例如 rotavg 分支还访问 `general_ops`、`symm_map` 等字段。当前发布清单没有明确标注可用的对称性 checkpoint，不能把普通 CSP 直接列为“给空间群即可生成”。 |

依据包括 [固定组成和 DNG 配置](https://github.com/ixsluo/CrystalFlow/tree/9c25ff0245d787efd87c9d1d797a8968443608cc/conf/model)、[训练数据配置](https://github.com/ixsluo/CrystalFlow/tree/9c25ff0245d787efd87c9d1d797a8968443608cc/conf/data)、[实际条件 embedding](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/diffcsp/pl_modules/conditioning.py#L137) 和 [权重发布清单](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1)。这次审阅了仓库公开配置和发布配对说明，未读取大 ZIP 内的 `hparams.yaml` 或加载权重。实际 `pred_type`、训练域、guide 配置、scaler 完整性和对两个源码 tag 的兼容性均待用目标文件确认。

- CSP 一个任务先用一个公式，`--num_evals` 给定候选数，`--batch_size` 决定推理批大小。应将单胞整数计数传给上游，必要时用独立的公式单元倍数保留用户意图，避免上游将小数用 `int()` 截断。当前 `-f` 虽接收多个值，但 `main()` 的 `num_evals_list` 只有一个元素，随后 `zip` 可能忽略后续公式。DNG 请求数为 `num_batches_to_samples × batch_size`。
- 这两个 CLI 没有 seed 参数。DNG 的原子数走 NumPy RNG，模型初始场用 Torch，最小接入应在调用前给 NumPy、Python、Torch 和 CUDA RNG 设置种子并实测固定批次是否可复现。CSP 转结构失败时上游可返回 `None`、跳过该结构并留有序号空洞，需记录真实产出和失败索引。上游 loader 用 `strict=False`，会尝试加载 scaler 并打印异常。部署前应核对缺失/多余张量、指定单一权重和所需 scaler，避免静默生成。
- 官方复现环境示例为 Python 3.11.9、PyTorch 2.3.1 CUDA 12.1、PyG 2.5.3、Lightning 2.3.2、Hydra ≥1.3。还涉及匹配 Torch/CUDA ABI 的 `torch_scatter` 等扩展、pymatgen、PyXtal、chemparse、p_tqdm/pathos、SMACT、OmegaConf、python-dotenv、einops、torchdyn 等。源码在 CUDA 不可用时不主动搬设备，具体 checkpoint 的 CPU 加载及吞吐待测。发布权重 ZIP 分别为 882,862,517 B 和 206,336,334 B。[官方环境](https://github.com/ixsluo/CrystalFlow/blob/9c25ff0245d787efd87c9d1d797a8968443608cc/README.md#L9-L41) · [发布资产元数据](https://api.github.com/repos/ixsluo/CrystalFlow/releases/tags/v1.0.0-alpha.1)
- 建议首测一张已分配的 GPU，以 batch 2 和显式 `--ode-int-steps 100` 起步。该模型内部仍在 `sample` 构造中间轨迹，CLI 不加 `--traj` 会减少导出和传回 CPU 的内容，显存峰值仍需测。CSP CLI 后处理会调用 p_tqdm worker 池。生产接入时宜按任务有界地转换结构，避免后处理并发超过分配 CPU。DNG 上游将 PT 写入模型目录，最小接入应在独立工作区写出结果，权重目录继续只读。

## 5. 独立运行验证

运行节点未暴露 `/dev/nvidia*`，`nvidia-smi -L` 无法连接驱动。现有 CryoXplorer Python 的 torch 为 `2.9.1+cu128`，`torch.cuda.is_available()` 返回 `False`，设备计数为 0。这说明当前执行环境无法做 CUDA 推理。测试全程使用临时目录，未安装依赖、下载模型权重、申请 GPU 作业或修改原项目算法。

### PyXtal · 实跑通过

将 SHA256 已通过 PyPI 校验的官方 wheel 解包至临时路径，用现有 `.Structure-search` Python 3.12.9 启动。直接调用原项目 API。以下命令在临时输出目录运行，`PX_LIB` 指向官方 wheel 的解包根目录。

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PX_LIB" \
/home/taokuijun/.Structure-search/bin/python - <<'PY'
from pathlib import Path
from numpy.random import default_rng
from pymatgen.core import Structure
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
from pyxtal import pyxtal

rng = default_rng(2718)
for i in range(1, 4):
    crystal = pyxtal()
    crystal.from_random(dim=3, group=225, species=["Na", "Cl"], numIons=[4, 4],
                        max_count=10, random_state=rng)
    assert crystal.valid
    path = Path(f"nacl-{i:02d}.cif")
    crystal.to_pymatgen(resort=False).to(filename=str(path))
    structure = Structure.from_file(path, primitive=False)
    assert structure.composition.get_el_amt_dict() == {"Na": 4, "Cl": 4}
    assert SpacegroupAnalyzer(structure, symprec=1e-2).get_space_group_number() == 225
    print(path, structure.formula, round(structure.volume, 6))
PY
```

| 文件 | 实际原子数 | 回读空间群 | 体积 Å³ | CIF SHA256 |
| --- | --- | --- | --- | --- |
| nacl-01.cif | Na 4、Cl 4 | 225 | 139.285468 | `4733378e3486249e5fc551da3d790fbd938362292b64990afc20fff45e6032ad` |
| nacl-02.cif | Na 4、Cl 4 | 225 | 263.909973 | `d9ddd923c4c7c48705b1ae161dea03a70d7a8d8b46b1e406261fd3f44778c47d` |
| nacl-03.cif | Na 4、Cl 4 | 225 | 148.790156 | `9e78e3a01cf841569ad5a74e397ecf42989de5afc3e44357f5bfae44ba383418` |

附加实测包括重新从 seed 2718 采样并逐项对比 `Structure`，以及用 `[1,1]` 触发 `Comp_CompatibilityError`。含导入、重复验证和 CIF 回读的总耗时为 1.44 秒，进程峰值 RSS 为 175,820 KiB。该数字仅适用于这个八原子示例。随后将三个 CIF 分别加载为 pymatgen `Structure`，调用本项目 `generation.export.export_candidates` 和 `candidates.candidate_info`。3 个 CELL 全部写出并通过回读，均为 `{"Cl": 4, "Na": 4}`，8 原子，约化式 `NaCl`。此项测到了数据格式边界，未启动正式 CryoXplorer Generator 任务或弛豫。

### MatterGen · 已尝试，0 个结构

在已存在的 `/home/taokuijun/.venvs/mattergen/bin/python`（3.10.18）运行该提交的源码。下面的 `MG_SRC` 指向源码目录，`PYTHONPATH` 仅用于直接从源码启动这次独立测试。两个命令均实际执行，进程退出前未开始加载模型。

```bash
export HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$MG_SRC"
MG_PY=/home/taokuijun/.venvs/mattergen/bin/python
"$MG_PY" -m mattergen.scripts.generate base \
  --model_path="$MG_SRC/checkpoints/mattergen_base" --batch_size=2 --num_batches=1 \
  --seed=2718 --record_trajectories=False
"$MG_PY" -m mattergen.scripts.generate chem \
  --model_path="$MG_SRC/checkpoints/chemical_system" --batch_size=2 --num_batches=1 \
  --seed=2718 --record_trajectories=False --diffusion_guidance_factor=2 \
  '--properties_to_condition_on={"chemical_system":"Li-O"}'
```

两次均报告 `ModuleNotFoundError: No module named 'fire'`。该虚拟环境还缺 torch、Lightning、PyG、Hydra、pymatgen。源码目录的两个 `last.ckpt` 均为指针。现有 Core 环境的 Torch、NumPy、ASE 版本与上游声明不同，因此复测应使用与选定发布版匹配的独立环境和真实本地权重。先检查基础模型能否导出两条结构、再用化学系统模型确认实际元素集合；两项均未通过真实推理验证。

### CrystalFlow · 已尝试，0 个结构

没有发现可复用的 CrystalFlow 环境，也未发现这次所需的生成权重。用现有 Core Python 运行一次 CSP 入口和一次 DNG 入口，以确认第一个实际阻碍。下面的 `CF_SRC` 指向 v1.0.1 源码，两个模型目录是试验占位路径。真正复测时，CSP 用已准备的模型目录，DNG CLI 用模型目录的临时工作副本，因为它会在该目录写 PT。

```bash
export PROJECT_ROOT="$CF_SRC" PYTHONPATH="$CF_SRC" PYTHONDONTWRITEBYTECODE=1
CF_PY=/home/taokuijun/.Structure-search/bin/python
"$CF_PY" "$CF_SRC/scripts/sample.py" \
  --model_path "$PWD/CSP-mp20" --save_path "$PWD/structures" \
  --formula Na4Cl4 --num_evals 2 --batch_size 2 \
  --ode-int-steps 100 --anneal_coords --anneal_slope 5
"$CF_PY" "$CF_SRC/scripts/generation.py" \
  --model_path "$PWD/DNG-mp20" --dataset mp_20 --num_batches_to_samples 1 \
  --batch_size 2 --ode-int-steps 100 --label p4
```

CSP 在导入 `chemparse` 时停止，DNG 进入 `eval_utils.py` 后在导入 `smact` 时停止，两者均未到模型加载。后续应在 Python 3.11 独立环境配置匹配的 Torch/PyG 扩展，核实 checkpoint 与仓库版本、`hparams.yaml` 和 scalers，再在已分配 GPU 上各以 2 条候选启动。首期只验收 CSP 的晶胞计数、CELL 和实际成功数。DNG 另核对同一批能否存放多个组成，并统计有效端点。

## 6. CryoXplorer P1/P2/P3 接入边界

| 项目边界 | 当前源码与文档 | 对 P4 的影响 |
| --- | --- | --- |
| P1 Registry / Adapter | [registry.py](src/cryoxplorer/generation/registry.py) 的 `GeneratorSpec` 和 `generator_adapter`，以及 [generators.py](src/cryoxplorer/config/generators.py) 的资源 YAML 处理。[Generator 契约](docs/generator-contract.md) | 三者使用 `candidates` 协议，只需声明支持的模式/设备和延迟导入的模块。Generator 负责规范化算法参数、声明资源、按原有顺序交付候选。AIRSS 的 seed/search 路径不需要用于这些后端。 |
| P2 Task / Candidate | [tasks.py](src/cryoxplorer/tasks.py) 的 `load_task_config`、`fixed_formula`，以及 [candidates.py](src/cryoxplorer/candidates.py) 的 `candidate_info` 和 `check_conditions`。[Task 契约](docs/task-contract.md) | `task_id` 与化学式独立。schema 4 对每条候选从 CELL 读实际原子计数，因此 DNG 不必预先知道化学式或按化学式拆任务。固定公式检查约化组成，固定晶胞计数需由 Adapter 在任务级二次核对。化学系统可验证元素集合。当前 info 没有空间群或完整结构，PyXtal 必要的空间群检查应在模型端导出前使用原始 `Structure` 实施。 |
| P3 Runtime / Bridge | [runtime.py](src/cryoxplorer/generation/runtime.py) 的 `write_external_request` 和 `finish_external`，以及 [bridge.py](src/cryoxplorer/generation/bridge.py) 的 `main`。[运行契约](docs/generator-runtime.md) | 可以把权重推理留在独立 Python 环境。Core 的外部 bridge 只交换 JSON 和 CELL 路径。目标模块须在外部解释器的隔离模式下可导入，临时设 PYTHONPATH 的手动测试方式不能直接当作部署。Runtime 设置线程、超时、CUDA 可见性，采样端仍要遵守设备约束。 |
| CELL 交付 | [export.py](src/cryoxplorer/generation/export.py) 的 `export_candidates` | 输入有序 pymatgen Structure 列表，按实际组成命名，排出独立序号，独占创建文件并对晶格、元素、分数坐标做往返校验。PyXtal 同环境直接复用。外部环境三者同样可按 ASE CASTEP CELL 格式写在 `workdir/candidates`，以单个文件读取方式跨边界。 |
| Frozen / Records / Resume | [generation/worker.py](src/cryoxplorer/generation/worker.py) 的 `write_prepared`、[frozen.py](src/cryoxplorer/generation/frozen.py) 的 `freeze_candidates`、[records.py](src/cryoxplorer/records.py) 的 `commit_candidate`、[workflow.py](src/cryoxplorer/workflow.py) 的 `_run_formula_locked` | Core 独立校验候选、输入文件和资源哈希，写 `prepared.json` 并原子冻结。后续选取未提交的候选进入 AP，或在纯生成时直接提交。发生中断时先恢复事务和已冻结候选。完整冻结之前重启可能重新采样，内部去噪步数不会保存为恢复点。CELL stem 是候选 ID。文件名唯一性不会把几何等价结构自动合并。 |
| Local / Slurm / AP | [execution.py](src/cryoxplorer/execution.py)、[slurm/execution.py](src/cryoxplorer/slurm/execution.py)、[worker.py](src/cryoxplorer/worker.py)、[ap.py](src/cryoxplorer/ap.py) | 两个执行器复用相同 worker。本地 CUDA 当前要求 `workers=1`，Slurm 使用每 task 的正数 GPU GRES，CPU 请求覆盖生成和弛豫中的较大线程预算。准备子进程和后代由现有 AP supervisor 处理。候选纯生成无需安装 AP Search/Relax 可执行文件。启用弛豫则沿现有 AP 调用和终态记录。 |

外部解释器与共享 CELL 导出的边界值得固定。P3 的 Core finalizer 接收已写好的 CELL，外部环境默认无需安装 Python ≥3.12 的 CryoXplorer。外部推理端可调用现有 ASE CASTEP writer 并遵循 CELL 约定，在 Core 独立验证。采用这条路径只需对照现有 CELL 精度、顺序和候选 ID 语义。为调用项目公共导出器而把整个 Core 装入旧版 Torch 环境，会把两套依赖再次绑在一起。

**本次验证。** 对现有 Registry、共享导出、任务入口、外部 bridge、任务恢复和执行相关的六个单元测试文件运行 pytest，80 项通过。测试里的外部模型和 AP 使用测试替身，证明现有边界行为，PyXtal 的真实生成证据单列于 §5。MatterGen、CrystalFlow、真实 GPU Slurm 调度与生产环境兼容性尚待验证。

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
/home/taokuijun/.Structure-search/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_generator_registry.py tests/unit/test_shared_export.py \
  tests/unit/test_tasks.py tests/unit/test_external_generator.py \
  tests/unit/test_task_recovery.py tests/unit/test_task_execution.py
```

## 7. 推荐的最小接入顺序

1. **PyXtal 首发固定组成。** 使用 P1 finite-candidates 和现有 CELL exporter。沿用现有公式/CSV 入口，将空间群、公式单元数、尝试上限和种子作为 Generator 专属设置。需要在同一次任务文件里给不同化学式不同群时，可使用 schema 4 的 `formula` 任务和 Adapter 自有 `normalize_conditions`。记录准确的晶胞计数语义和种子，有界采样并验收真实结构。首期代码范围可限于新的 Generator 模块、Registry 注册、对应配置及测试。
2. **MatterGen 先接无条件，再开化学系统。** 在 P3 外部运行环境中调用固定版本的上游生成入口，用本地 `mattergen_base` 权重和 `record_trajectories=False`，通过 P2 `--task-config` 区分任务与实际组成。化学系统在跑通对应 checkpoint 后再开放，写清“允许元素集合”与“产物元素集合相等”的选择。空间群及物性用明确 checkpoint 和受支持字段扩展，固定组成留待取得 CSP 权重。单个任务进程可复用加载好的模型处理多个小批。跨任务或跨 GPU 的常驻模型服务不属于这个最小接口。
3. **CrystalFlow 先接一个本地 CSP 资产。** 先核实 MP-20 固定组成 checkpoint 的来源、许可、`hparams.yaml`、scaler 和兼容源码，并独立跑通一个公式的 2–5 条。适配时以已有 `load_model` 和实际 `sample` 为主，保留上游采样算法，使用完整晶胞计数。导出走任务临时目录，避免写权重和让原生无界后处理池影响 CPU 分配。DNG 在另一个经验证的 checkpoint 上使用同样桥接，按 `unconditional` 给出组成各异的 CELL。压力、形成能和对称性配置待获得匹配资产和实测数据后评估。

三者统一的验收条件是小样本先完整经过独立生成、实际构成校验和 CELL 读回，再用真实 Generator 分别跑 `generate-only` 和小规模弛豫。验证冻结后恢复不重新采样，资源哈希变更能拒绝恢复，记录与文件名一致，空输出和取消有明确状态。GPU 后端另在实际分配的计算节点核对设备、显存、执行时间与 Slurm 恢复。P4-A 交付为本报告，正式 Adapter、项目依赖和业务代码没有变更。
