# TCSP 2.0 结构生成模块提取与集成分析

更新日期：2026-11-06。本文件为 TCSP 集成分析的唯一维护入口。第 1–9 节为初次静态分析快照，第 10 节为 3.1 原版基准记录；
第 11 节补充 3.2 核心提取，第 12 节记录项目环境验证及 Transformers 升级。第 13 节为按最新要求修订的简化接口设计，第 14 节记录 3.3 实施与验收，第 15 节记录阶段 4 正式集成。
当前独立模块已通过 Transformers 5.22.1 对照，并完成 CELL 导出与现有 replay 的 Mock 桥接；
阶段 4 已完成统一 Generator 配置、注册和 CLI 自动桥接；当前参数与数量适配以第 16 节为准。

## 1. 结论与分析边界

**推荐提取“模板检索 → 相似度排序 → BERTOS 氧化态筛选 → 替换枚举 → 未弛豫结构”这一条路径，保留原函数及顺序。** 不带入 CHGNet、原版批处理、结果汇总和评估。先以冻结 CELL 候选接入现有 Workflow 的 replay 路径验证，再为注册表补充最小的候选准备能力；无需另建执行框架。

优先解决四件事：

1. 明确复现基线中的原版异常行为，尤其首行跳过、替换方向、候选数量与排序；不要把修复算法问题混入首次提取。
2. 当前 Generator 只有 AIRSS seed 准备能力，直接注册 TCSP 函数仍会走 `ap run search`，不能完成接入。
3. 项目环境缺少 Transformers/tokenizers/safetensors，且与 `.TCSP` 的 Python、PyTorch、pymatgen 版本不同。
4. TCSP 根目录是 MIT，但 `BERTOS/LICENSE` 是 GPLv3；代码复用、模型与模板数据的分发边界需在实施前核实。

本报告以本地实际源码为准：TCSP 根目录 `/home/taokuijun/packages/TCSP`，Git HEAD 为 `428dc70cf1844252f2e950796c5e96819911dcad`；其 remote 指向 `https://github.com/usccolumbia/TCSP.git`。BERTOS 为本地未跟踪资源，不能用 TCSP commit 代替其版本标识。项目以当前工作树的 0.2 源码为准，工作树已有大量无关修改，本次未改动这些文件。

完成的检查仅包括源码阅读、资源目录/CSV 检查、包元数据读取、文件哈希，以及隔离执行一个纯匿名式函数；未导入 TCSP 主程序、未加载模型、未推理或弛豫，未联网、安装或下载。本报告是设计建议，不代表运行验证通过。未修改架构/模块历史文档，因为本次没有实施架构、API 或行为变更。

## 2. 从 main.py 开始的完整流程

### 2.1 调用链

下列 TCSP 路径均相对其源码根目录；`main.py` 除 `input_parser()` 外全部是模块顶层执行语句，没有可直接调用的 `main()`。

```text
main.py 导入
 ├─ BERTOS/bertos.py：导入时加载 tokenizer、config、模型
 └─ utils.py：导入时读取 element_dissimilarity.pkl，设置 CUDA_VISIBLE_DEVICES
input_parser() → formula / topn / templatedir / outputdir
 → data/data.csv
 → utils.generate_full_anonymized_formula(query 和每条 full_formula)
 → templateCandidates.csv
 → shell: python3 find_similarformula/find_compositionX_new3.py
     → find_similar_formulas(..., num_processes=8)
       → Pool.map(calc)
         → formula_euclidean_distance(query, template)
       → 按化学式去重、按得分升序 → similar_formulas.csv（无表头）
 → 主程序读 CSV 并跳过第一行
 → BERTOS.bertos.guess_os(query / 每个模板化学式)
 → 比较氧化态值的排序元组；无兼容项时回退全部模板
 → 截取前 topn 个模板化学式
 → 跳过 reduced_formula 与目标相同的模板
 → 对每个模板化学式，按 data.csv 顺序遍历全部 material_id
   → utils.replacementPair(query, template)
     → 再次 guess_os(query / template)
     → 氧化态一致：同价元素排列组合
     → 不一致：组成比例分组 + element_dissimilarity 最小距离（此分支有缺陷）
   → 对替换方案去重、pair_euclidean_distance 评分并排序
   → switch_replacepairs → element_replace(模板 CIF 文本, 映射, 临时文件)
   → Structure.from_file(临时 CIF)                  ← 未弛豫候选在此形成
   → SpacegroupAnalyzer.get_space_group_number()    ← 弛豫前空间群
   → utils.get_relaxed_structure_and_energy()
     → StructOptimizer() → relax(structure, verbose=True)  ← CHGNet 弛豫
   → CifWriter(弛豫后结构) → 最终 CIF
   → best_template_results[template_formula] 被不断覆盖
 → 字典中的末次结果按替换得分排序 → 打印 Final Selected CIFs
```

### 2.2 关键函数、输入输出和作用

| 位置 | 输入 → 输出 | 实际作用 / 依赖 |
| --- | --- | --- |
| `main.py:32 input_parser` | CLI → Namespace | `--input` 默认 NdOsO4，`--topn` 默认 5；`--templatelist`、`--output`、`--relax` 后续未使用 |
| `utils.py:190 generate_full_anonymized_formula` | 化学式 → 匿名字符串 | 依赖 Composition；按原有元素顺序标 A/B/C，使用完整计数并 `int(count)`，不是标准约化匿名式 |
| `find_similarformula/find_compositionX_new3.py:14 formula_euclidean_distance` | 两个化学式 → float | 元素按 `(电负性 X, 原子序数)` 排序配对；跳过相同元素，计算 embedding 欧氏距离并加不同元素族惩罚，除以不相同配对数 |
| 同文件 `calc:55` / `find_similar_formulas:63` | 化学式、候选 CSV → 排序 CSV | 异常得分 99999；缺 embedding 也返回 99999；按化学式字典去重；稳定排序保留等分项原先次序；固定默认 8 进程 |
| `BERTOS/bertos.py:133 guess_os` | 化学式 → `{元素: 整数氧化态}` | Composition 约化后逐原子展开 token；BERT token classification 的 argmax 标签减 5；重复元素后一次预测覆盖前一次；不是多氧化态枚举 |
| `utils.py:74 replacementPair` | 目标式、模板式 → 替换配对列表 | 同氧化态分支输出 `(目标元素, 模板元素)`；同价元素组内穷举排列，只保留不同元素对；依赖 BERTOS、itertools，回退分支还依赖 NumPy 与 dissimilarity |
| `utils.py:50 pair_euclidean_distance` | 一个替换方案 → float | 再次读 embedding；只对方案中的配对计算欧氏距离和元素族惩罚，按配对数平均；与模板检索距离是两个评分步骤 |
| `utils.py:217 switch_replacepairs` | 配对列表 → 反向列表 | 让正常分支的 `(目标, 模板)` 变为 CIF 所需的 `(模板, 目标)` |
| `utils.py:181 element_replace` | CIF 文本、配对、输出路径 → 替换文本，同时落盘 | 依次调用字符串 `replace`；不移动原子、不缩放晶格、不做结构搜索 |
| `main.py:111–115` 顶层循环 | 模板 CIF + 映射 → Structure、空间群 | 真正构建候选的组合是 `element_replace → Structure.from_file`，不存在另一个神经网络结构生成函数 |
| `utils.py:197 get_relaxed_structure_and_energy` | Structure → 弛豫后 Structure、能量/原子 | 每次新建 CHGNet StructOptimizer；异常返回原结构与 None，但调用方格式化 energy 时仍可能失败 |
| `main.py:117–131` | 弛豫结构等 → CIF、打印摘要 | 文件名包含替换得分、能量、弛豫前空间群、模板式、material_id；不是未弛豫产物 |

> `space_group_diff` 变量实际统计“元素族不同”的配对数，并非空间群差异。模板相似度未使用化学计量权重；匿名式匹配是先行约束。

### 2.3 BERTOS、模板和化学筛选的关系

- **模板库提供全部几何信息**：晶格、分数坐标、原子位置来自已有 CIF。TCSP 生成的是化学替换候选，未发现体积调整、随机位移或新增原子坐标优化步骤。
- **BERTOS 只预测氧化态**：tokenizer/config/权重在 `bertos.py:111–131` 导入时加载；`guess_os` 不返回结构。默认加载 CPU 模型，代码没有 `.to('cuda')`；设置 `CUDA_VISIBLE_DEVICES=0` 不意味着 BERTOS 自动在 GPU 运行。
- **氧化态筛选只比较每种元素一个值的多重集合**（`main.py:82–89`），不比较该氧化态对应的化学计量，也没有显式电中性校验；没有兼容模板才回退所有检索结果。
- **元素替换由两级排序驱动**：先模板化学相似度，再同价置换方案距离；CHGNet 能量并不参与上述筛选，也不参与最终字典排序。
- **推理细节需保留**：`guess_os` 没有 `no_grad/inference_mode` 包裹，计算了 softmax 概率和展示字符串但只返回字典；`parse_args` 中 `max_length=50` 未作用到实际 `encode`。本地模型 config 的位置上限为 200，长公式有超长风险。

## 3. 原版行为与提取风险

这些结论来自源码；除匿名式示例外，本次未执行问题分支。

| 优先级 | 证据和问题 | 对提取与对照的影响 |
| --- | --- | --- |
| P0 | 相似度脚本 `find_similar_formulas` 不写表头，`main.py:80` 使用 `[1:]` | 始终丢弃排序第一项。现存 SrTiO3 文件第一项恰为 Sr1Ti1O3，但其他输入可能丢失有效异式模板；首次对照应记录此行为，单独决定修复 |
| P0 | `utils.replacementPair:137/142/170` 用小写 `elements`，模块只定义 `ELEMENTS`；核对两个环境中的 wildcard 导入来源也未定义 `elements` | 氧化态不一致的回退分支会遇到未定义名称；SrTiO3 成功不能覆盖这个分支 |
| P0 | 同函数 `:173–174` 回退分支构造 `(模板, 目标)`，主程序 `:112` 仍反转 | 即使修复变量名，回退方向仍与正常分支不一致；不能只做名称替换就声称算法正确 |
| P0 | `element_replace` 顺序全文字符串替换 | 元素名子串、交叉映射和连锁替换可改变 CIF 标签或导致组成错误；结构级 `replace_species` 更合理，但会改变原行为，必须独立验证后决定 |
| P1 | 匿名式保留元素顺序和完整倍数，计数转 int | 隔离原函数实测：SrTiO3→ABC3，Sr2Ti2O6→A2B2C6，O3SrTi→A3BC。项目约化/规范化输入可能改变候选集合；非整数计数亦不可靠 |
| P1 | 正常替换分支只按价态分组，未按元素计数约束配对 | 同价不同计数元素的排列可能产生错误组成；候选必须在进入 Workflow 前校验目标组成 |
| P1 | `main.py:91/103–119` topn 限制模板式；相同目标式在截取后才被跳过；每式遍历全部 ID/方案 | topn 不是结构数量上限，不应映射成 Workflow 的 max_attempts 或 target_successes |
| P1 | `best_template_results[formulaT]` 只留末次值，候选已全部写盘；清理只遍历字典值 | 打印的“最佳”是最后一次覆盖结果；较低分先遍历而后被覆盖；更早文件不被这段清理找回，磁盘集合可能多于打印清单 |
| P1 | `main.py:95/116` 无条件初始化 CHGNet 并弛豫 | `--relax` 不生效；不能通过 CLI 选项获得纯生成。第一次初始化的 relaxer 也未被后续函数使用 |
| P1 | 固定 cwd 路径、共享 CSV、导入全局加载、覆盖 CUDA 可见设备 | 不可在多公式 worker 中直接复用原入口，可能互相覆盖并破坏设备分配 |
| P1 | `subprocess.call(..., shell=True)` 不检查返回码，硬编码 python3 | 可误用环境、读到旧 CSV；输入公式也被拼进 shell；应改直接函数调用 |
| P1 | `main.py:98–100` 递归删除 outputdir | 绝不能带入现有生产输出目录；原始脚本也不应用于复跑基准目录 |
| P2 | 相同 material_id 的临时文件名复用；文件名分数仅保留三位、没有方案 ID | 单进程顺序下暂时可用，跨方案可能同名覆盖；集成需稳定唯一 ID 和完整分数元数据 |
| P2 | `replacementPair` 对单元素同价组未在循环末尾加入分组 | 可能令 pre_patterns 为 None；需要独立边界 fixture，不能由多元素 SrTiO3 推断可用 |

推荐首次版本保留可执行正常路径的算法顺序，显式标注 `original` 行为。对无法执行/错误组成分支明确报错并保留诊断；变量名、方向、字符串替换和首行跳过修复应成为单独、有对照样例的变更，不能静默混入性能优化。原版异常结果与适配器安全拒绝应分别计数。

## 4. 最小提取范围

这里的“删除”指不纳入将来的提取包，**不删除原目录任何代码或数据**。

| 分类 | 代码清单 | 建议 |
| --- | --- | --- |
| 必须保留 | `main.py:53–91,103–115` 的筛选、遍历、排序与替换前半段 | 搬入一个可调用的候选枚举函数，保持数据行/稳定排序/方案顺序 |
| 必须保留 | `utils.generate_full_anonymized_formula`, `replacementPair`, `pair_euclidean_distance`, `switch_replacepairs`, `element_replace` | 优先复用函数体；危险分支按第 3 节显式处理 |
| 必须保留 | `formula_to_composition`, `ELEMENTS`, `element_dissimilarity` | 服务回退算法；首版即使拒绝该缺陷分支，也保留源码与资源供后续对照 |
| 必须保留 | 相似度脚本的 `formula_euclidean_distance` / `calc` 评分语义 | 抽去 CSV/Pool 外壳后可顺序计算；保持异常得分、去重、等分顺序 |
| 必须保留 | `BERTOS.bertos.guess_os` 的编码与标签还原 | 参数化模型路径、延迟加载；保持模型、词表、元素顺序和重复元素覆盖语义 |
| 可以移除 | `get_relaxed_structure_and_energy`、CHGNet 导入及两处 StructOptimizer 初始化 | 全部由现有 Workflow/AP 承担弛豫 |
| 可以移除 | `main.py:117–134` 能量文件名、best_template_results、清理、摘要 | 用未弛豫候选及来源元数据替代；不复刻“最后一次覆盖即最佳”逻辑 |
| 可以移除 | `process_formulas.py`、`collect_results.py`、`comp_success.py` | 前者是 shell 批处理，后两者是结果收集/匹配；复用现有 executor、records、evaluation |
| 可以移除 | `download_bertos.py`、`download_database.py`、训练/数据集脚本、归档 ZIP/tar.gz | 运行依赖已备齐的本地只读资源；不包含下载或训练入口 |
| 可以简化 | `convert_to_pretty_formula`, `pair_distance`, `manage_output_directory` 和未用 import | 不在主生成链；`pair_distance` 还引用未导入的 ElMD，不需要为此增加依赖 |
| 需要修改 | cwd 资源路径、导入副作用、全局 CSV、硬编码设备、脚本参数与退出 | 显式资源根、工作目录与配置；只写当前 workspace，不修改全局环境或 `chdir` |
| 后续优化 | embedding 重复读取、重复 BERTOS 推理、8 进程 Pool | 先固定基线再缓存；不改变排序。模型单实例、按公式缓存需先确认结果稳定性 |

不必把每个函数拆成一个模块，不必引入 service、DAG、通用 stage 或生成专用 worker。

## 5. 依赖与资源

### 5.1 算法—依赖—资源关系

```text
模板过滤：pandas + pymatgen Composition ← data/data.csv
模板距离 / 替换评分：pymatgen Element + math ← matscholar-embedding.json
氧化态：torch + transformers + tokenizer runtime
       ← vocab.txt + ICSD_CN/config.json + ICSD_CN/pytorch_model.bin
替换枚举：itertools + pymatgen +（回退 NumPy ← element_dissimilarity.pkl）
未弛豫晶体：pymatgen Structure/CIF ← mixed_data4/<material_id>.cif
输出适配：pymatgen AseAtomsAdaptor + 已有 ASE → CASTEP CELL
弛豫：现有 Workflow → AP → 所选后端；不依赖 TCSP 的 CHGNet
```

本地 `data.csv` 经标准库 CSV 单次扫描确认 **731,293 行**，来源字段实际为 MP=154,718、DM=529,803、C2DB=16,789、MC3D=28,848、MC2D=1,135；DM 的语义不单凭字段名推断。README 宣称包含 MP/Materials Cloud/C2DB/GNoME。本次未对 73 万 CIF 全量完整性/唯一性核验。

embedding 实测为 103 个元素、每个 200 维；`ELEMENTS` 顺序为 H 至 Lr，回退矩阵与此索引顺序耦合，不可重排。pickle 本次只哈希、未反序列化，矩阵形状与数值有效性待可信资源检查。模板库、embedding、矩阵都是科学输入，不能只记录文件路径。

模型实际使用 `BERTOS/trained_models/ICSD_CN/`，本地权重 8,972,151 字节，config 为 12 层、hidden_size=120、4 attention heads、14 标签、位置上限 200；词表位于 `BERTOS/tokenizer/vocab.txt`。其他 ICSD/oxide 模型、训练数据和模型 ZIP 不在这条调用链内。资源建议继续保持外部只读目录，不把整个数据库复制进 Python 包。未来记录 CSV、模型、词表、embedding、矩阵及实际使用 CIF 的内容哈希；集群各节点必须能访问冻结资源。

### 5.2 当前环境的实际差异

README 和本地运行脚本指定 `/home/taokuijun/.Structure-search`。下表由两个解释器读取 distribution metadata 得到，未加载模型。当前工具 shell 处于 conda base，PATH 无 ap；不能把 shell 当作项目环境。

| 项目 | `.Structure-search` | TCSP `.TCSP` | 影响 |
| --- | --- | --- | --- |
| Python | 3.12.9 | 3.9.23 | 项目 pyproject 要求 >=3.12，不应整体搬用 Python 3.9 环境 |
| NumPy | 2.4.4 | 2.0.2 | 回退排序和 pickle 兼容性需验证 |
| pandas | 2.3.3 | 2.3.3 | 已有，不需新增 |
| pymatgen | 2025.10.7 | 2024.8.9 | Composition、CIF 解析、对称性/序列化需做跨版本对照 |
| ASE | 3.26.0 | 3.26.0 | 可复用 CELL 写入/读取能力 |
| PyTorch | 2.9.1 | 2.8.0 | 已有 torch；模型加载与推理数值不能只凭版本推定一致 |
| transformers | 缺失 | 4.57.6 | 纯生成仍必须补齐 BERTOS 推理依赖 |
| tokenizers / safetensors | 缺失 / 缺失 | 0.22.2 / 0.7.0 | Transformers 的相关运行依赖；以未来选定版本的依赖解析为准 |
| CHGNet | 缺失 | 0.3.8 | 提取后无需安装 |
| airsspy | 0.1.4 | 未检查 | 项目已具备 AP 路径；不应改写 optimizer/calculator |

项目 `pyproject.toml` 基础依赖为 ase/mp-api/pandas/pymatgen/rich，科学环境中的 torch/airsspy 并未由此完整声明。安装元数据显示 cryoxplorer=0.1.0，但 editable direct_url 指向本仓库，源码/pyproject 已为 0.2.0；实施验证需核实实际 import 源和发行元数据，避免报告错版本。

原版 `tcsp_environment.yml` 指定 Python 3.9，`itertools-s` 实际未在主链使用（代码用标准库 itertools）。BERTOS requirements 中旧 pandas==1.3.5、pymatgen==2022.0.17，以及 datasets/accelerate/evaluate/seqeval/tensorboard 属于整套历史开发环境，不应整体套入当前项目；主链没有这些训练接口调用。TensorFlow、ElMD、requests 也不是提取后核心运行依赖。

`guess_os` 使用的 `Composition.to_reduced_dict` 在当前 pymatgen 中仍存在但已标记 deprecated，后续可用 `as_reduced_dict()` 等价替换并比较元素顺序。现阶段只确认静态兼容入口，不声称推理可直接运行。若将来补依赖，优先评估基准已成功使用的 Transformers 4.57.6 与现有 torch 的组合，采用可选生成依赖并锁定验证版本；不整体升级环境，也不预先安装。本次无需重新实现 BERT 或距离库，现有函数与已有 pymatgen/ASE 足够。

### 5.3 许可证与资源分发

TCSP `LICENSE` 为 MIT（2025 MLEG），复用需保留声明；但本地 `BERTOS/LICENSE` 明确为 GPLv3，不能将嵌套代码一概按 MIT 处理。实施前应核实 BERTOS 推理代码的复用方式、项目发布方式及 GPLv3 适用要求；模型权重、embedding 和多来源数据库的许可需要分别查证，代码许可证不自动覆盖全部数据。可以先使用已有本地资源做内部对照，但发布/打包方案不能绕过这些确认。本次未查询外部许可条款，亦未新增依赖或复制第三方代码。

## 6. 与当前 Generator / Workflow 的兼容性

### 6.1 实际接口，不沿用历史设计

| 当前文件/函数 | 当前契约 | 对 TCSP 的含义 |
| --- | --- | --- |
| `src/cryoxplorer/generation/registry.py:prepare_generator` | `(name, formula, template_bytes, workdir) → Path`；注册表只有 airss，延迟导入 | 返回 seed 文件路径，不是结构迭代器；旧 GenerationBackend Protocol 已不在当前源码 |
| `generation/airss.py:prepare_seed` | 删旧 #FORMULA、写 formula.cell | 只准备 buildcell 输入，真正 AIRSS 生成在 AP search 内 |
| `workflow.py:prepare_run` | 非 replay 强制要求 seed_cell；冻结 seed/hash；检查 AP | 加一条 registry 记录不足以让 TCSP 运行；生成资源配置也没有现成字段 |
| `workflow.py:_prepare_batch` | 搜索准备 seed；replay 则复制冻结 CELL 并建立 entries，operation=relax | TCSP 结构可利用后者的显式原始输入与恢复机制 |
| `workflow.py:_run_formula_locked` | 非 replay 还会在 .seed 调一次 prepare_generator 并发布 seed | 不能把昂贵、有写候选副作用的 TCSP 生成塞进现有 prepare_seed 位置，否则额外运行且上下文不足 |
| `ap.py:command` | search→`ap run search --seed ... --nmax ...`；generate→增加 --build-only；relax→`--cell inputs/*.cell` | TCSP 应进入 relax 输入路径，不能拿其 CELL 再让 buildcell 生成 |
| `workflow.py:_ingest` / `records.py:commit_candidate` | 基于原始 CELL、完整 RES、收敛状态校验后发布，最后提交 JSON | 不允许 TCSP 自行认定弛豫成功、写终态、删除公共目录 |
| `cli.py:_workflow_args/_workflow_main` | 当前 CLI 没有 --generator，也未传 generator 参数 | 未来可增加通用算法选择/配置传递，不能增加 TCSP 专属执行分支 |
| `execution.py` / `worker.py` / `slurm/execution.py` | 同一 formula worker、CPU 槽位、取消与资源分配 | 不需要 TCSP 专用 Slurm 脚本或调度器 |

`records.commit_candidate` 对原始输入目前主要检查非空文件和哈希，generate 路径不会完整解析并校验原始组成；搜索路径校验的是 RES。因此 TCSP 适配层需要先校验 Structure 的晶格、有限坐标、物种/占位及目标组成，不能依赖事后 RES 才发现字符串替换错误。

### 6.2 推荐接入路线

本节保留初期设计背景；3.3 以第 13、14 节最新简化约定为准，不实施强制 manifest 或 metadata 冻结/透传。

**第一步：冻结候选桥接验证。** 提取的纯生成函数只返回未弛豫结构及元数据，在独立的新临时候选库转为 `<library>/<formula>/generation/<id>.cell`。使用现有 `prepare_run(input_candidates=...)`/CLI `--input-candidates` 运行后续 AP 弛豫。直接用已有 ASE `castep-cell` 写入，保留晶格与分数坐标，往返读取验证。该步骤不需要改写现有 Workflow；它是验证桥接，不是另建一套弛豫循环。只用 CIF 不能直接 replay，当前扫描只接受 CELL。当前 replay run 仅冻结路径和哈希，TCSP 详细来源还需要独立清单；正式集成后应固化到 run/候选记录，避免来源断链。

**第二步：按需扩展现有注册表的准备契约。** 保留 AIRSS 的 seed 准备，增加一种有限候选准备能力，返回有序候选及来源映射；用简单函数/字段表达即可，不引入庞大类层级。Workflow 根据通用能力接收 CELL、建立现有 batch entries，再调用 `ap.execute(..., 'relax', ...)`；generation-only 则直接通过现有提交机制提交 GENERATED，不调用 AP search。算法特有检索/BERTOS/替换都在 `generation/tcsp` 内，CLI/Slurm 只传通用算法名及冻结配置。

必须同步处理的最小公共边界：

- `prepare_run` 的 seed-only 预检与科学资源快照；AIRSS 保持现有行为，TCSP 不强制伪造 seed。
- `.seed` 发布与 `_prepare_batch` 的统一准备结果；TCSP 候选只生成一次，不能每批从第一模板重复开始。
- 准备结果应表达有序候选、稳定 candidate_id、来源和“已耗尽”。`topn` 仍指模板式数量；Workflow 的 max_attempts/成功数独立控制，有限候选耗尽不能自动算成功。
- 最简可先每公式冻结候选清单，再按现有 start/size 切片；生成途中以逐候选原子写入和完成标志恢复，不新增第二套阶段状态机。后续若出现真正规模问题再考虑流式优化。
- BERTOS 生成同样需要超时、取消与线程上限。不能把模型推理长时间放在不受监控的 seed hook；实施时复用现有有界子进程的进程组清理模式，保持 AP 专责弛豫，不把 TCSP 算法塞入 ap.py。依赖应在选中 TCSP 后才延迟导入。
- 稳定 ID 由模板 ID、完整替换方案及其哈希派生，不含弛豫能量、CPU 数或 attempt；元数据保存原始输入式、规范式、模板完整式、模板来源、两类 score、氧化态、映射、资源哈希。attempt 仍只作内部计数。

外部只读资源路径可配置，但科学身份由内容哈希确定。并发数、Slurm CPU 数或分块不能改变候选集合与顺序。保持结构输出 `formula/{generation,generation-orig,relax/backend/run_id}`、控制目录独立、单 writer、发布 intent 与最后 JSON 提交；不向公共结构目录写检索 CSV/模型缓存。

## 7. 推荐的最小模块结构

下列仅为后续拟议结构，本次未创建代码：

```text
src/cryoxplorer/generation/
  registry.py              # 现有延迟选择，未来加最小能力描述
  airss.py                 # 保留现有 AIRSS 实现
  tcsp/
    __init__.py            # 纯生成入口：formula + 资源配置 → 有序 Structure/来源
    utils.py               # 复用原替换、匿名式与两种距离函数；不带调度/弛豫
    bertos.py              # 复用推理，显式路径、延迟模型加载
外部 TCSP 资源根/
  data.csv + mixed_data4/ + matscholar-embedding.json + element_dissimilarity.pkl
  tokenizer/ + ICSD_CN/{config.json,pytorch_model.bin}
```

首版三个 TCSP 文件足够：入口容纳原主程序筛选/枚举；相似度评分并入 utils，不额外保留 shell 脚本/CSV 中转；BERTOS 因模型生命周期独立成文件。CELL 转换与来源映射放入口的小函数中即可，不建立新的 IO 框架。先保留 `element_replace` 的独立临时文件语义以方便对照，文件放当前工作目录内且命名唯一；验证后才考虑内存 `Structure.from_str`。

## 8. 实施顺序与验收方法

1. **固定对照材料**：保存本次 commit、源码/资源哈希及 `.TCSP` 实际版本；只读保留现有 SrTiO3 输出。明确对照对象是全部写盘候选、打印子集还是弛豫前候选，三者不能混用。
2. **补齐最小行为 fixture**：在项目临时目录用少量假模板、固定氧化态与 embedding 覆盖匿名式、排序、同价排列、回退报错、元素子串、错误组成和空候选。先不加载真实模型，不依赖生产数据。
3. **完成纯生成提取**：先不改检索/替换数学规则；移除 CHGNet 与危险输出管理，参数化资源路径。必要缺陷修复逐项隔离，保存变化前后候选清单。核实许可和环境后，安装动作另行取得用户授权。
4. **做 SrTiO3 分层对照**：获准进行后，在新临时目录用同一模板库/词表/权重比较匿名式候选 ID、排序、氧化态、top_templates、替换映射、候选组成/晶格/坐标。原 `.TCSP` 可作为参照环境，但不重跑原 main 覆盖既有目录。
5. **验证 CELL 桥接**：CIF→Structure→CELL→读取后核对元素、晶格、分数坐标与周期边界下结构等价，不以文本哈希判断跨格式结构等价。通过现有 replay、records 与 matching 检查未弛豫阶段；Workflow 后端的弛豫结果另行比较。
6. **最后接注册表**：用假生成函数/假 AP 检验同一个 worker 的生成、固定尝试、成功目标、耗尽、恢复和取消；回归 `test_workflow.py`、`test_output_layout.py`、`test_records.py`、`test_execution.py`、`test_slurm_workflow.py` 中受影响场景。保留 CPU 槽位、进程清理、模型不可变与 SIGTERM 回归。

### SrTiO3 当前基准的限制

用户已确认原版在 `.TCSP` 中成功生成 SrTiO3。本地 `test_original_SrTiO3/` 有 **8 个 CIF**，均以 `Ba1Ti1O3` 为模板、替换分数约 0.477；与 CSV 中该模板式对应的 8 个 material_id 一致。命名中的能量不同、空间群标记不同，支持“topn 不等于候选数”的源码结论；本次没有重算这些能量或重新鉴定空间群。

原 main 删除替换临时 CIF，现存产物是 CHGNet 弛豫后结构，不能直接作为未弛豫结构逐坐标真值。后续需要在不修改原源码的条件下，用只读加载的原纯函数/独立测试驱动，在弛豫入口前捕获候选；不能把 CHGNet 后的晶格差异算作提取错误。SrTiO3 只验证正常价态路径，必须补其他公式/小 fixture 覆盖缺陷分支。

### 主要剩余风险

- 修复原版 bug 会改变候选集；保留 bug 又可能失败或产生错误组成，必须有明确版本化行为和诊断。
- 跨版本 Composition 顺序、CIF 解析、NumPy 等分排序、模型推理与对称性容差可能改变候选与得分；不要提前做公式约化、去重或标准化。
- 原版每式全表扫描并为大量模板反复推理，模板排列可能阶乘增长；先用小 fixture，再经授权做有限真实验证，避免直接运行全库搜索。
- 多来源模板可能包含目标或近同构参考结构；原版只跳过相同 reduced_formula，正式 benchmark 要记录库版本及是否有额外排除策略；公平性策略变化需与算法提取分开。
- 许可、数据库完备性、长公式/部分占位和未知元素、跨节点资源可见性均未完成运行验证。

## 9. 分析快照（SHA-256）

用于复核本次结论和后续防漂移；尚未为 731,293 个模板建立全量哈希清单。

| TCSP 相对路径 | SHA-256 |
| --- | --- |
| main.py | `9771e5ccc7c12073f63776712f291b880905144051d0811c208e9d70cdcb40f1` |
| utils.py | `2acca5f13d197ba018609e82d53335986c850bc7a20a94add115cd0003206fec` |
| find_similarformula/find_compositionX_new3.py | `c37a4a798f9bfafb6e0197cec5e30e500333f5cd83228eaf873eb51db6acdfdd` |
| BERTOS/bertos.py | `60cc9748fb071cf8f6e595826a6ed974030bda70bd7834b839b4b081af7d0405` |
| BERTOS/tokenizer/vocab.txt | `705eed98b864cf992552c9d07b1d6a32bb7d79b4125a1c13113ae3025aa49879` |
| BERTOS/trained_models/ICSD_CN/config.json | `fbdef1a2ee103588499dec8d4031d1dab988b3d81badeb3fa9706e8bf4bd78c2` |
| BERTOS/trained_models/ICSD_CN/pytorch_model.bin | `e2f4d0db519eb3fd10e1e3c1427d7366b10778af2d0f970fcad0a975503997cc` |
| data/data.csv | `1c6653f9e6f811d36b35b831ebd31e53e4eb3ce1f4f2c3013d28f324895fc6a6` |
| data/matscholar-embedding.json | `b299272ebb3e59113006758b1a2f4056eb7df3fe28987b2d0a3de341c1247417` |
| data/element_dissimilarity.pkl | `40999e03de2eed9e8704ce2e65f743e183a11bfb8856a54d435dc5b61615f37c` |

## 10. 3.1 阶段：原版未弛豫候选基准（2026-11-05，已完成）

本节更新第 1–9 节的静态分析状态：已实现独立捕获工具并运行真实 BERTOS 推理；仍未提取正式 Generator、修改 Workflow 或执行 CHGNet 弛豫。此前关于“未加载模型”的描述仅适用于初次静态分析。

### 10.1 实现方法与文件

- 脚本：`scripts/analysis/tcsp_unrelaxed_baseline.py`。
- 离线保护测试：`tests/unit/test_tcsp_baseline_capture.py`。
- 完整基准：`reports/modulu_spilit/baselines/SrTiO3-topn1-20261105/`。
- 运行日志：`reports/modulu_spilit/SrTiO3-topn1-20261105.log`。

脚本用 `runpy.run_path` 执行原版 `main.py`，通过 CPython `sys.settrace` 的行事件调整 `frame.f_lineno`，仅设置两处跳转：

1. 第 95 行跳至第 98 行，跳过未使用的 `StructOptimizer()` 初始化。
2. 每次到第 116 行、尚未调用 `get_relaxed_structure_and_energy` 时，捕获当前 `replaced_structure`、模板 ID、方案及评分，保存临时 CIF 的原始字节，然后跳至第 120 行执行原来的临时文件清理。

因此模板检索、完整 731,293 行扫描、原相似度子进程（默认 8 个进程）、首行跳过、BERTOS、全部替换枚举与评分排序均执行原代码。没有复制生成算法、改 AST 函数体、缓存/代替氧化态预测、修正排序或改用结构级替换。AST 只用于定位和校验上述跳转位置；布局不符即拒绝运行。导入端另以失败保护对象代替 `chgnet.model.StructOptimizer`，意外构造优化器会立刻抛错，不导入实际 CHGNet 或加载其模型。

原版 `get_relaxed_structure_and_energy` 的函数定义仍来自原始 `utils.py`，但不进入函数。捕获发生在原版 `SpacegroupAnalyzer` 之后、弛豫之前；使用实际执行帧提供的结构，不从弛豫后 CIF 逆推。

隔离工作目录中的 `data`、`BERTOS`、`utils.py` 为只读使用的原资源链接；相似度脚本按原始字节复制到真实子目录，避免目录软链接让 `../similar_formulas.csv` 写回 TCSP。CSV、临时 CIF 与缓存都留在项目内。禁写 pyc、开启 HF 离线模式，`python3` 指向当前 `.TCSP` 解释器；线程设为 1，并记录在 provenance 中，不改变数学规则。输出目录必须不存在，所有结构/JSON 均独占创建；失败也保留诊断，不覆盖旧结果。

### 10.2 执行命令与环境

在项目根目录使用已有环境执行（复跑须将输出改为**新的目录**）：

```bash
/home/taokuijun/packages/TCSP/.TCSP/bin/python -B \
  scripts/analysis/tcsp_unrelaxed_baseline.py \
  --tcsp-root /home/taokuijun/packages/TCSP \
  --formula SrTiO3 --topn 1 \
  --output-dir reports/modulu_spilit/baselines/SrTiO3-topn1-20261105 \
  --reference-dir /home/taokuijun/packages/TCSP/test_original_SrTiO3
```

本次 Python 3.9.23、torch 2.8.0、transformers 4.57.6、tokenizers 0.22.2、safetensors 0.7.0、NumPy 2.0.2、pandas 2.3.3、pymatgen 2024.8.9，与原 `.TCSP` 环境一致。捕获执行约 66.26 秒（不含前置哈希/目录准备），退出码 0；未安装依赖、下载资源或执行优化器。源码 commit 仍为 `428dc70cf1844252f2e950796c5e96819911dcad`，关键源码/模型/数据库哈希与第 9 节一致。

### 10.3 检索、氧化态与候选结果

| 项目 | 实测结果 |
| --- | --- |
| 输入 | SrTiO3，topn=1，匿名式 ABC3 |
| 匿名式匹配模板行数 | 1,669 |
| 相似度按化学式去重后数量 | 1,384 |
| 原版跳过的第一行 | Sr1Ti1O3，score=0.0（保留原行为） |
| 氧化态兼容化学式数 | 330 |
| 选中模板式 | Ba1Ti1O3（相似度排序第 2 位） |
| 目标氧化态 | Sr:+2、Ti:+4、O:−2 |
| 模板氧化态 | Ba:+2、Ti:+4、O:−2 |
| 原始函数总预测次数 | 1,400：目标 1 次、筛选 1,383 次、8 个 ID 的替换各 2 次 |
| 模板相似度 / 每个候选替换评分 | 均为 0.47696110502104794 |
| 原函数替换配对 | `(Sr, Ba)`，经原 switch_replacepairs 实际应用 `(Ba, Sr)` |
| 全部捕获候选数 | 8；没有只取最终打印子集 |

以下严格按原版实际生成顺序排列；每个结构均为 5 原子 SrTiO3，来源数据库字段 MP：

| 顺序 | 模板 ID | 弛豫前空间群 | 体积 Å³ | 最小原子间距 Å |
| --- | --- | --- | --- | --- |
| 1 | mp-504715 | 221 | 100.489173 | 2.324573 |
| 2 | mp-5986 | 99 | 65.327100 | 1.841801 |
| 3 | mp-644497 | 38 | 111.543409 | 1.749472 |
| 4 | mp-19990 | 123 | 85.164225 | 2.056234 |
| 5 | mp-5777 | 38 | 65.573107 | 1.868821 |
| 6 | mp-1076932 | 38 | 125.856288 | 1.760298 |
| 7 | mp-5020 | 160 | 65.635649 | 1.885873 |
| 8 | mp-995191 | 38 | 85.458324 | 1.973794 |

全部与 `test_original_SrTiO3/` 的 8 个结果在“模板 ID + 模板式”的多重集合上吻合，替换评分按原命名规则取三位小数后均为 0.477，空间群也与原文件名标记一致；没有数量或来源差异，不需要调整结果。旧文件无法恢复原生成顺序，因此不把目录字母排序当作原顺序证据；本次顺序直接来自执行帧。

### 10.4 结构与可追溯性验证

**原 `.TCSP` 环境内，8/8 候选的 11 项检查全部通过：**

- 元素比例为 SrTiO3、占位有序且完整，晶格与坐标有限，体积为正。
- `Structure.is_valid(tol=0.5)` 通过，最小间距见表；这是结构几何合法性检查，不代表动力学/热力学稳定。
- 候选晶格矩阵、逐站点分数坐标与来源模板保持一致（坐标按周期比较，绝对容差 `1e-8`）。站点物种与原实际应用的 Ba→Sr 映射吻合。
- 保存的是原替换临时 CIF 的逐字节副本；重新读取后与弛豫入口处内存结构的物种、晶格、分数坐标一致。

**项目 `.Structure-search` 环境再独立读取 8/8 候选通过：**使用 pymatgen 2025.10.7、NumPy 2.4.4，核对 CIF 哈希、逐候选 sidecar 与 manifest 一致性、组成、晶格、坐标和几何合法性；另从来源模板副本独立应用结构级 Ba→Sr 以验证预期站点与几何关系。此结构级操作仅用于验证，未用于生成或更改已保存候选。详见 `verification-structure-search.json`。

两个环境间的验证仅覆盖结构读取与几何一致性。项目环境仍缺 Transformers，**未验证其中的 BERTOS 推理**；本次可靠对照来自原 `.TCSP` 环境。也未重新验证旧结果能量、旧结果弛豫后坐标或物理稳定性。

捕获前后比较的原版源码、模型/词表/数据库等资源、8 个参考 CIF、实际使用的 8 个模板 CIF，以及原目录的 `templateCandidates.csv`/`similar_formulas.csv` 哈希均未变。原 TCSP Git 工作树的既有修改/未跟踪条目保持原状。

产物布局：

```text
SrTiO3-topn1-20261105/
  provenance.json                     # 原参数、解释器/包版本、commit、源码/模型/资源哈希、捕获脚本哈希
  selection.json                      # 完整排序表、被跳过首项、兼容式列表、top_templates
  oxidation_predictions.json          # 全部 1,400 次实际 guess_os 调用，保留重复调用与顺序
  candidates/0001_mp-504715.cif        # 直到 0008_mp-995191.cif，共 8 个未弛豫 CIF
  candidates/0001_mp-504715.json       # 同名元数据：映射、两种评分、顺序、模板哈希、晶格/坐标与验证
  manifest.json                       # 完整候选清单与对照结论，不是原版最终打印列表
  verification-structure-search.json # 项目环境独立几何/文件核验
  checksums.sha256                    # 本地实体产物校验清单（不追踪外部目录软链接）
  work/                              # 原版中间 CSV、原字节相似度脚本和只读资源链接
```

独立验证文件中保存了 manifest/provenance 内容哈希；每个 CIF 的哈希既在同名 JSON 也在 manifest。实际使用模板逐文件哈希进入每个候选记录；不声称为整个 CIF 库建立了全量文件清单。原始候选数组未重新按评分或文件名排序，编号就是捕获顺序。

### 10.5 已知行为、测试与后续建议

1. **topn=1 仍输出 8 个结构是原算法行为**：topn 限制模板化学式，选中 Ba1Ti1O3 后遍历全部 8 个 ID。
2. 首行跳过实际发生，本例跳过 Sr1Ti1O3；未修复。正常分支的原始配对及反转也完整保留。价态不匹配回退的未定义变量/方向缺陷、本报告第 3 节其他公式风险仍未触发或修复，不能由本例推断通用可用。
3. 因跳过整个弛豫后分支，`best_template_results` 不再填入内容，原主程序日志中的 Final Selected CIFs 为空是捕获机制的预期结果，**不是没有生成候选**。本基准以捕获的 8 个结构和 manifest 为准，不用这个末尾摘要作验收。
4. 捕获器依赖 CPython 行跳转及当前主程序布局。原码更新须重新校验 AST 和源码哈希，不能把该机制当作未来正式 Generator 实现。
5. 后续提取应先在小资源 fixture 上核对正常替换逻辑，再在获准的真实运行中对照本次检索结果、1,400 次氧化态序列、模板 ID/映射/完整评分、候选顺序和结构几何；跨 CIF 序列化允许文本不同，结构应在声明容差内一致。算法修复单独形成对照变更。
6. 下一阶段的 CELL 转换与 replay 接入尚未实施；本次基准只解决“原版弛豫前真值”。未来仍需确认依赖/许可，并测试回退分支、不同计数同价元素及元素名子串问题。

验证命令：

```bash
/home/taokuijun/.Structure-search/bin/python -B -m pytest -q tests/unit/test_tcsp_baseline_capture.py
```

结果：**5 passed**。测试全用临时源码/结构，不读取生产库或模型；覆盖行跳转确实跳过优化器和弛豫、完整保留多个候选、原布局变动时拒绝执行、参考多重计数/未知文件、几何/物种变化检测、重复氧化态调用观测。`git diff --check` 通过。没有改动 `src/cryoxplorer`、Workflow、Generator 接口、依赖声明或 TCSP 原始源码。


## 11. 3.2 阶段：核心生成模块提取（已完成）

### 11.1 实现与调用边界

新增独立模块 `src/cryoxplorer/generation/tcsp/`：

| 文件 | 职责 |
| --- | --- |
| `__init__.py` | 导出 TCSPResources、TCSPGenerator |
| `core.py` | 原匿名式检索、化学相似度排序、氧化态筛选、替换枚举、未弛豫 Structure 与来源记录 |
| `bertos.py` | 本地词表和检查点的延迟推理；模型按对象复用，不缓存原版重复氧化态调用 |
| `LICENSE-TCSP.txt` | 保留所改编 TCSP 算法的完整 MIT 声明 |

`TCSPResources` 显式配置数据库 CSV、模板 CIF 目录、embedding、模型目录与词表目录；
`TCSPGenerator(resources).generate(formula, topn=1)` 返回候选列表，每项包含未弛豫的
`pymatgen Structure` 和 metadata，另返回完整 selection、逐调用 oxidation_predictions、资源哈希。
元数据保留模板 ID/化学式/来源、模板哈希、原始配对、实际替换方向、完整评分、候选顺序和弛豫前空间群。

纯生成不写磁盘、不改变 cwd/GPU 环境、不依赖共享 CSV、runpy、sys.settrace 或外部 Python 子进程。
没有 CHGNet、批处理、评估、调度或发布逻辑；AIRSS 与现有执行接口未改动。
通过 [独立比较脚本](../../scripts/analysis/compare_tcsp_generation.py) 保存实验 CIF 和比较结果，
核心模块本身只返回内存对象。

直接调用示例（在 `.Structure-search` 中运行）：

```python
from pathlib import Path
from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources

root = Path("/home/taokuijun/packages/TCSP")
resources = TCSPResources(
    database=root / "data/data.csv",
    template_dir=root / "data/mixed_data4",
    embeddings=root / "data/matscholar-embedding.json",
    model_dir=root / "BERTOS/trained_models/ICSD_CN",
    tokenizer_dir=root / "BERTOS/tokenizer",
)
generator = TCSPGenerator(resources)
result = generator.generate("SrTiO3", topn=1)
for candidate in result["candidates"]:
    structure = candidate["structure"]  # 未弛豫 pymatgen Structure
    metadata = candidate["metadata"]    # 生成顺序、模板 ID/哈希、映射、完整评分等
```

`result` 另含 `selection`、逐调用 `oxidation_predictions`、`resource_sha256` 和
`oxidation_filter_fallback_used`；`topn` 限制模板式数量而非结构数，返回全部候选。
实例不支持多线程同时调用，应由调用方管理生命周期；没有为此新增 worker。

### 11.2 保留行为与明确拒绝项

| 路径 | 处理 |
| --- | --- |
| 匿名式筛选 | 保留元素顺序、完整计数和原 int 转换；不提前约化目标式 |
| 模板距离 | 原电负性排序、embedding 欧氏距离和元素族惩罚，Python math 逐项计算；异常距离仍为 99999 |
| 排序 | 稳定去重/升序，与原 Pool.map 的有序结果相同；直接函数循环，不启动 8 个子进程 |
| 第一项跳过 | 明确保留无表头结果 `[1:]` 行为；不修复 |
| 氧化态筛选 | 保留排序值集合比较、无兼容项时的全模板回退，以及先截 topn 再跳过同化学式的顺序 |
| 同价替换 | 同组稳定排列与笛卡尔积、去掉同元素对；保留 `(目标, 模板)` 配对和实际反向应用 |
| CIF 替换 | 保留顺序全文字符串 replace；用内存 `Structure.from_str` 代替临时文件/重读 |
| 错误价态回退 | 不搬入原 `elements` 未定义、方向不一致的坏分支；明确 ValueError，未替换为其他算法 |
| 单元素分组缺陷 | 明确拒绝，未静默修复 |
| 非整数输入/错误组成/无效结构 | 明确拒绝；不自动补原子、调整晶格、改映射或跳过不合格候选 |

生成后验证目标组成比例、有限晶格/坐标、正体积、有序占位和 0.5 Å 最小间距。
若字符串替换或同价不同计数置换产生错误组成，报告模板 ID/映射并失败，不静默返回部分候选。
模型/词表/CSV/embedding 在复用实例时变动会被哈希检查拒绝；实际使用的 CIF 也记录哈希并在生成结束复核。
不读取旧 fallback 所需 pickle：该分支未获修复，也未验证，因此不保留一个无用且有反序列化副作用的依赖。

上述拒绝项保留为明确限制，不通过补原子、改映射或调整晶格使错误候选通过。

BERT 网络与 tokenizer 复用官方 Transformers API，不复制或导入 GPLv3 的 BERTOS 推理脚本；
外部模型、模板与数据不随包分发。模型/数据重新分发许可仍需单独核查，不能由 TCSP 根目录 MIT 推定。
推理使用[官方 Transformers API](https://github.com/huggingface/transformers)，不重写 BERT、训练代码或 tokenizer。
输入约定为原子展开顺序、结尾空格和 special tokens；使用 `reduced_composition.as_dict()`，
省去不参与返回值的 softmax/展示字符串。缺失或不完整检查点、超长输入、非一原子一 token 均明确拒绝，
不截断序列、不补造权重；当前 v5 原词表解析细节见第 12.2 节。


### 11.3 初次提取验证（历史）

按当时用户建议，先用已有 `.TCSP` 环境通过 PYTHONPATH 加载新模块，未调用原算法脚本。
[3.2 对照结果](stage3.2/SrTiO3-topn1-TCSP/comparison.json)显示：
完整检索/筛选与 1,400 次预测精确一致；按第 10.3 节顺序生成 8 个候选，
来源、映射、评分、物种、组成均一致，晶格与分数坐标最大差为 0。

当时 `.Structure-search` 只完成离线逻辑和 CIF 核验，相关测试为 20 passed、1 skipped，
真实推理因缺依赖尚未运行。这是历史状态；**后续第 12 节已补齐项目环境的完整验证**。
独立 Python 调用方式见第 11.1 节，项目环境测试命令见第 12.4 节。

初次提取真实生成约 26.67 秒，退出码 0；第 10.3 节的候选顺序/空间群同样得到复现。
使用小型本地随机 BERT 检查延迟初始化、模型复用、eval、重复元素末次预测、位置上限和临时目录清理，
[最终六项均通过](stage3.2/predictor-fixture-TCSP-clean.json)。首次在项目 NFS 上放置临时 safetensors 时，
功能检查通过，但 mmap 权重引用导致目录清理报错；随后改用本地临时目录并释放引用，完整退出码为 0。
[首次清理失败记录](stage3.2/predictor-fixture-TCSP-cleanup-failure.json)仍保留，没有将失败描述为通过。
这是测试临时文件生命周期问题，未给生成模块增加删除或 NFS 兼容层。

[项目环境的独立 CIF 核验](stage3.2/verification-structure-search.json)在当时验证了读写和几何一致性，
不替代真实推理；后者已由第 12 节补齐。所有候选/预测工件及各自环境快照保持原位。

## 12. 项目环境验证与 Transformers 升级（已完成）

### 12.1 顺序、版本及环境保护

实际按“4.57.6 安装 → 旧版基准 → PyPI 查询/解析 → 新版升级 → API 适配 → 回归”实施。
运行环境为 `/home/taokuijun/.Structure-search`，没有再用 `.TCSP` 验证本次升级。
从 PyPI 官方 release 列表排除预发布、开发和全部撤回版本，2026-11-05 查询的最新稳定正式版为 5.22.1，
要求 Python>=3.11、PyTorch>=2.6，与现有环境兼容；查询记录见
[PyPI 版本证据](transformers-upgrade-20261105/pypi-latest-stable.json)。

| 依赖 | 初始兼容基 | 最终验证版本 |
| --- | --- | --- |
| Transformers | 4.57.6 | 5.22.1 |
| tokenizers | 0.22.2 | 0.23.1 |
| huggingface-hub | 0.36.2 | 1.31.0 |
| safetensors | 0.7.0 | 0.8.0 |
| Click | 8.3.1（原环境已有） | 8.4.2（新版 Hub 强制要求的最低版） |

Python 3.12.9、PyTorch 2.9.1、NumPy 2.4.4、pymatgen 2025.10.7、pandas 2.3.3、ASE 3.26.0 均不变。
regex 2026.1.15、hf-xet 1.8.0 保持初始兼容基版本；新版还补齐 typer 0.27.3、shellingham 1.5.4、
annotated-doc 0.0.5 等上游必需依赖。所有最初已有包中，只有 Click 因硬性版本要求改版。

当前 `pyproject.toml` 的 `tcsp` extra 锁定表中五项及 torch>=2.6，regex/hf-xet 改由上游约束管理；
不安装 transformers[torch] 全套、TensorFlow、CHGNet 或训练依赖。整个项目仍要求 Python>=3.12。


安装前先冻结初始包做 dry-run，仅在解析发现 Click 冲突后放开这一必要依赖，其余版本继续冻结。
wheel 逐个通过官方 PyPI SHA-256 校验后安装；`pip check` 通过。
CryoX run/AP relax 的 help 冒烟通过，未执行弛豫。环境完整快照、下载校验与解析计划都保存在
[升级实验目录](transformers-upgrade-20261105/)。

### 12.2 已定位的差异与 API 适配

**Python 浮点差异：** 项目环境旧版首次对照因精确模板分数比较失败，715 个分数有微小差异，
最大为 8.881784197001252e-16；Ba→Sr 的替换分数差为 3.3306690738754696e-16。
根因是 Python 3.12 对浮点 sum 的精度改进，朴素逐项累加可重现 Python 3.9 的旧值。
没有改动生成算法求和；比较器对模板相似度和替换评分使用绝对容差 1e-12，排序/离散字段/预测仍严格相等。
[诊断记录](transformers-upgrade-20261105/python-sum-diagnostic.json)及旧版首次失败结果均保留。

**新版词表加载差异：** 原 vocab.txt 中 ID 45/79 的 token 分别为 `Nb  `/`Re  `，各含两个尾随空格。
新版默认直接读文件会剥离空格，造成 34 次编码、11 次预测改变，兼容模板式由 330 变为 332；
尽管最终 8 个 SrTiO3 结构仍相同，这次试验没有被判为通过。
[完整诊断](transformers-upgrade-20261105/tokenizer-diagnostic.json)和未适配结果原样保留。

最终改用 v5 正式 `BertTokenizer`，通过其官方 `vocab` 字典参数传入原 token→行号（ID）映射，
读词表仅去换行，保留所有原字符。没有硬编码 Nb/Re、修改词表、改变模型输入序列或输出规则。
模型仍本地加载完整权重、延迟初始化、eval/inference_mode、argmax 后减 5、重复元素保留末次预测；
新增词表大小与模型检查点一致性校验，不引入版本分派或兼容包装。

### 12.3 最终验证结果

| 检查 | 结果 |
| --- | --- |
| 旧版单元验证 | 21 项原有测试 + 2 项比较器测试通过 |
| 新版单元验证 | 27 项通过，无跳过；追加默认 AIRSS 惰性导入检查通过 |
| 检索与筛选 | 1,669 模板行、1,384 个排序化学式、330 个兼容式，选中 Ba1Ti1O3 |
| 升级前后 token 编码 | 全部 1,400 条精确相等 |
| 升级前后氧化态预测 | 全部 1,400 次输入/顺序/预测字典精确相等 |
| 候选来源、顺序、映射、组成、物种 | 全部 8 个及其来源元数据精确相等 |
| 升级前后评分、晶格、周期分数坐标最大差 | 均为 0 |
| 两版对照原始 3.1 | 均通过；晶格容差 1e-8 Å、周期分数坐标 1e-8、分数绝对容差 1e-12 |
| 资源与边界 | 原 TCSP 源码/关键资源、3.1 基准、核心算法与 AIRSS/registry/Workflow/CLI/AP 源码不变 |

以上是升级前后**直接对比**的结果，不是仅分别在容差内对照第三方基准；
[升级等价性记录](transformers-upgrade-20261105/upgrade-equivalence.json)包含各项严格比较结果。

主要工件：

- [升级简报](transformers-upgrade-20261105/README.md)及[最终汇总](transformers-upgrade-20261105/upgrade-summary.json)。
- [4.57.6 成功对照](transformers-upgrade-20261105/transformers-4.57.6-validated/comparison.json)。
- [5.22.1 适配后成功对照](transformers-upgrade-20261105/transformers-5.22.1-adapted/comparison.json)。
- [安装前快照](transformers-upgrade-20261105/environment-before.json)、
  [旧版快照](transformers-upgrade-20261105/environment-4.57.6.json)、
  [新版快照](transformers-upgrade-20261105/environment-5.22.1.json)。
- 同目录还保留首次浮点严格比较失败、v5 未适配试验、完整 token/预测序列、测试日志和 checksums.sha256。

`pyproject.toml` 已写入验证版本；架构、模块变更及排错文档同步更新。
测试补充词表尾随空格与 ID、加载报告错误、词表大小、比较器数值容差及顺序严格性、默认 AIRSS 惰性导入等覆盖。
单元测试仅用临时 CSV/CIF、embedding、固定预测器和小型模型，不读取生产库；
另覆盖稳定并列排序、topn 后同式排除、置换次序、全文替换风险、组成/几何拒绝、资源变动、
无文件/cwd/GPU 环境副作用和位置上限。比较脚本保留多出候选并标记失败，候选不足也失败，不截断凑数。
默认不选择 TCSP 时不导入 TCSP/torch/Transformers；显式构造 TCSP 对象也不加载模型。

### 12.4 当前测试命令与剩余范围

在项目根目录运行真实对照，输出使用每次新建的目录：

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
/home/taokuijun/.Structure-search/bin/python -B scripts/analysis/compare_tcsp_generation.py \
  --resource-root /home/taokuijun/packages/TCSP \
  --baseline reports/modulu_spilit/baselines/SrTiO3-topn1-20261105 \
  --output-dir "reports/modulu_spilit/transformers-upgrade-20261105/manual-SrTiO3-$(date +%Y%m%d-%H%M%S)"
```

```bash
/home/taokuijun/.Structure-search/bin/python -B -m pytest -q \
  tests/unit/test_tcsp_generation.py \
  tests/unit/test_tcsp_baseline_capture.py \
  tests/unit/test_tcsp_comparison.py
```

当前验证针对原版 vocab.txt 约定、SrTiO3/topn=1 和异常 fixture，不能据此宣称所有体系均已验收。
原算法错误回退仍明确拒绝；模型/数据重新分发许可仍需核查；当时尚未实施 CELL/replay；后续 3.3 实施见第 14 节。

多公式性能优化、流式候选接口和 GPU 推理尚未扩展；当前验证与调用约定仍以 CPU 独立生成为主。

## 13. TCSP 3.3 简化设计与阶段 4 边界（修订）

2026-11-05，按用户最新要求修订。此前本节提出的强制 library.json、metadata 冻结/透传及
Workflow 清单接收方案已撤回，**不作为 3.3 的实施要求**。本阶段以候选 CELL 为核心输出，
metadata 是可选附件；实际实现和验收记录见第 14 节。

### 13.1 当前接口与调用链

| 模块 | 输入 → 输出 | 职责 |
| --- | --- | --- |
| AIRSS prepare_seed / registry | formula、template bytes、workdir → seed Path | 准备 seed，真正生成仍由 AP search 完成 |
| TCSPGenerator.generate | TCSPResources、原始 formula、topn → dict | 未弛豫 Structure/metadata，完整检索、预测及资源哈希 |
| TCSP export_candidates | candidates、output_dir、save_metadata=False → list[Path] | 顺序导出 CELL，写后验证；可选同名 JSON |
| Workflow prepare_run | input_candidates 根目录 → libraries 路径/哈希 | 扫描 formula/generation 下 CELL，按文件名排序并冻结输入 |
| Workflow _prepare_batch / _ingest | 冻结 CELL → 批次 → RES/记录 | 复用原 replay、恢复、停止和提交逻辑 |
| AP / records | inputs/*.cell → 弛豫 / 提交 | 不识别 TCSP 或其 metadata |

```text
TCSPGenerator.generate → export_candidates
 → <input_root>/<formula>/generation/candidate_0001.cell ...
 → prepare_run(input_candidates=input_root)
 → 原 formula worker → AP relax → records
```

源码：[TCSP 核心](../../src/cryoxplorer/generation/tcsp/core.py)、
[导出](../../src/cryoxplorer/generation/tcsp/export.py)、
[Workflow](../../src/cryoxplorer/workflow.py)、[AP](../../src/cryoxplorer/ap.py)。

### 13.2 参数、顺序和 metadata 约定

- TCSP topn 仍表示模板化学式数量，不表示结构数量；SrTiO3/topn=1 保留全部 8 个候选。
- max_attempts、target_successes、chunk_size 和弛豫 batch 保留原 Workflow 含义。
- 导出名固定宽度补零，按输入列表顺序从 candidate_0001.cell 编号；候选多于 9,999 时统一扩展宽度。
  因此现有 sorted(CELL) 就能保持顺序，不需要 manifest 或改动读取器。
- 文件名表示本次导出的顺序，不承诺跨独立导出的全局科学 ID；Workflow 原样保留文件 stem 为 native ID，
  记录已有 run/formula/candidate_id 和输入内容哈希，attempt 仍只作内部计数。
- 默认仅写 CELL，不访问候选 metadata。save_metadata=True 时增加同名 JSON，保存 export_order、
  cell_file 和完整候选 metadata（模板、映射、评分等）；不改变 CELL 字节。
- JSON 不进入 libraries/batch/终态记录，不作运行前置条件；缺失或损坏不影响 replay。
  replay 中原有 spec.generator 默认值也不能视为来源算法证明，本阶段不改其语义或增加来源透传。
- TCSP 原始 formula 仍直接传入核心；目录名由调用方按现有 normalize_formula 选择。
  不把目录规范化结果静默用作 TCSP 检索输入。

### 13.3 最小导出接口

```python
def export_candidates(
    candidates: list[dict],
    output_dir: Path,
    *,
    save_metadata: bool = False,
) -> list[Path]:
    ...
```

传入 result["candidates"] 即可。output_dir 是具体 generation 目录，必须不存在；
不自动扫描旧目录、追加编号或覆盖文件。目标目录保留 CELL/可选 JSON，不创建 library.json、run.json、
状态文件或独立发布系统。真正 Workflow 输出仍由现有 records 的 intent/终态提交保护。

转换复用 AseAtomsAdaptor、ASE CASTEP writer/reader，positions_frac=True、precision=16；
为 writer 提供 keyword_tolerance=3、check_castep_version=False 的离线 cell 描述，reader 使用
calculator_args={"keyword_tolerance": 3}，不启动 CASTEP 或进行 calculator 求值。
验证物种/组成、晶格和周期分数坐标；不对称化、缩放或约化晶胞。

### 13.4 3.3 的文件边界

| 文件 | 本阶段范围 |
| --- | --- |
| generation/tcsp/export.py | 新增简单 CELL 导出、往返校验、可选 JSON |
| generation/tcsp/__init__.py | 导出 export_candidates 函数 |
| tests/unit/test_tcsp_export.py | 新增导出及 Mock replay 测试 |
| tests/unit/conftest.py | 原 Mock AP 增加显式启用的真实 CELL 读取选项，默认行为不变 |
| 报告、架构与模块记录 | 说明简化方案、实测结果和限制 |

TCSP core.py、BERTOS、当前依赖、AIRSS、registry、Workflow、records、CLI、AP 均不需修改。
没有 manifest 接收、metadata 冻结/透传或新状态管理逻辑。

### 13.5 3.3 与阶段 4

3.3 顺序：复用生成 → 导出全部 CELL → 校验 → 直接 input_candidates replay → Mock/回归验收。
现有 generate_only + input_candidates 限制不变，导出目录不是可供 evaluation 冒充的已提交 Workflow 运行。

本节为 3.3 时点的后续计划；阶段 4 已完成，详见第 15 节。原建议是统一通用准备入口，返回 seed 或已生成 CELL 路径列表两种结果，
同时保持算法专属配置、有限候选耗尽及恢复语义；不强迫 AIRSS 先输出 Structure。
是否扩展来源信息应另行按实际需求决定，metadata 不作为本阶段执行契约。MatterGen/CrystalFlow 不提前实现。
生成侧预算/取消、模型资源冻结与流式批次仍需阶段 4 单独验证，不能借用 AP timeout 宣称已覆盖。

### 13.6 验收标准

1. 8 个候选完整导出，CELL 往返与 3.1 的物种/组成一致，晶格≤1e-8 Å、周期分数坐标≤1e-8。
2. 默认仅 CELL；启用 JSON 时 CELL 字节不变，名称唯一、顺序稳定、既有目录拒绝覆盖。
3. 原 replay 正常读取、分批执行、停止和恢复；没有 metadata 同样成功，损坏 JSON 也不被读取。
4. 现有 AIRSS/Workflow/replay 回归通过；核心算法和执行模块哈希不变。
5. Mock 记录与真实计算严格区分，执行完成或 AP 返回 0 不能代替物理收敛判断。

## 14. 3.3 阶段：候选 CELL 导出与现有 replay 桥接（已完成）

2026-11-05，执行环境 `/home/taokuijun/.Structure-search`。采用第 13 节修订后的简化方案：
**CELL 是核心输出，metadata 可选，Workflow 不读取或依赖 metadata。**

### 14.1 实际实现

新增 [export.py](../../src/cryoxplorer/generation/tcsp/export.py)，从 TCSP 包公开 export_candidates：

```python
paths = export_candidates(result["candidates"], output_dir)
paths = export_candidates(result["candidates"], another_new_dir, save_metadata=True)
```

- 默认目标目录只有 candidate_0001.cell 至 candidate_0008.cell，输入顺序就是导出顺序。
  文件名统一补零；输入数量超过四位时统一加宽，保证 sorted(glob("*.cell")) 顺序。
- save_metadata=True 时同名 JSON 记录 export_order、cell_file 和完整候选 metadata；
  JSON 不参与 CELL 内容，也不影响数量、排序或 Workflow。
- 复用 ASE 和 AseAtomsAdaptor，分数坐标、16 位精度、显式离线参数；
  文件写入后重新读取，核对组成/物种、晶格和周期分数坐标，绝对容差 1e-8。
- 预检空输入、有序占位、有限坐标/晶格和正体积。已有目标目录（包括空目录）拒绝覆盖，路径不允许软链接。
  导出失败只清理本次创建的文件；没有库清单、额外状态、编号追加或结果发布框架。
- 核心生成算法、BERTOS、依赖配置均未改动。没有修改 workflow.py、records.py、registry.py、ap.py、
  cli.py、airss.py；通过既有 input_candidates 即可工作。

现有 Mock AP 只在 FAKE_PARSE_CELL=1 时读取真实 CELL 并生成对应五原子 RES，其他测试保持原行为。
这个分支仅供测试，不是实际计算；没有为 TCSP 增加生产执行分支。

### 14.2 真实候选与文件验证

重新调用现有 TCSPGenerator 生成 SrTiO3/topn=1 的全部 8 个未弛豫候选，导出两套文件，并与 3.1 原始 CIF 对比。
候选模板及顺序仍为第 10.3 节的 8 个模板，未修改输入生成算法。

| 验证项 | 实测结果 |
| --- | --- |
| 默认导出 | 8 个 CELL，无 JSON/清单 |
| 开启 metadata | 8 个 CELL + 8 个同名 JSON |
| 两种模式的 CELL | 逐文件字节完全相等 |
| 文件名与顺序 | candidate_0001.cell 至 candidate_0008.cell，唯一、排序稳定，无丢失/覆盖 |
| 与 3.1 组成/物种 | 8/8 一致，均为 5 原子的 SrTiO3 |
| 晶格矩阵最大绝对差 | 4.8184022592544124e-17 Å |
| 周期分数坐标最大绝对差 | 2.220446049250313e-16 |
| 格式往返 | 8/8 通过，全部远小于 1e-8 容差 |

[完整验证记录](stage3.3/verification.json)保存每个 CELL 的模板 ID、误差、哈希及环境版本。
导出工件分别位于 `stage3.3/cell-only/SrTiO3/generation/` 和 `stage3.3/with-metadata/SrTiO3/generation/`。
报告目录中的验证 JSON 是本次实验记录，不属于必需的候选输入格式，Workflow 不使用它们。

### 14.3 Mock replay 与回归

两套**真实生成并导出的 8 个 CELL**均使用原 input_candidates 入口运行 Mock AP：

- 每批 3 个，实际批次为 [3, 3, 2]；全部命令是 relax，没有调用 search 或 TCSP 重新生成。
- 两次均提交 8 条记录，native ID 保留 candidate_0001 至 candidate_0008；RES 含正确的 5 原子及 Sr/Ti/O 组成。
- libraries 只含既有 path/sha256，没有 metadata 字段；JSON 可不存在，单位测试中故意损坏 JSON 后仍能重放。
- 测试另覆盖未达成功目标时输入耗尽、尝试预算耗尽、达到成功目标、完成后 resume 不重算，
  以及 SIGTERM 后保留首个结果、仅重放未完成候选。
- Mock 的能量和收敛标志为合成值，**8 条 Mock CONVERGED 仅用于校验执行/提交，不代表物理收敛**。

受影响回归共 **97 passed**：新导出/桥接 10 项，以及 TCSP、AIRSS/Workflow、输出布局、records、CLI、
本地 CPU/取消与 Slurm 等现有回归；见 [回归日志](stage3.3/regression-tests.log)。
额外显式启用的 3.1 原始 8 候选集成测试 **1 passed**，只读本地基准、在临时目录导出，不执行模型或弛豫；
见 [集成测试](../../tests/integration/test_tcsp_export.py)及 [日志](stage3.3/baseline-export-integration.log)。
单位测试都使用可丢弃结构和 Mock AP，不读取生产数据。

```bash
/home/taokuijun/.Structure-search/bin/python -B -m pytest -q tests/unit/test_tcsp_export.py

CRYOX_RUN_TCSP_EXPORT_INTEGRATION=1 \
/home/taokuijun/.Structure-search/bin/python -B -m pytest -q tests/integration/test_tcsp_export.py
```

### 14.4 真实 AP 检查：与 Mock 分开记录

使用已有本地 `2023-12-03-mace-128-L1_epoch-199.model`，CPU 单 worker/单线程，
只消费 candidate_0001，最多 2 步，候选超时 60 秒、总预算 75 秒；输入及输出都在新的实验目录，未覆盖旧结果。

| 检查 | 实际结果 | 结论 |
| --- | --- | --- |
| AP/Symmetrix/MACE | 约 60 秒超时，进程被终止，无有效 RES，记录 INVALID | 未完成真实弛豫，不能算通过 |
| AP/ASE/MACE | 约 11.84 秒，完成优化调用并提交有效 5 原子 SrTiO3 RES，状态 NONCONVERGED | 真实 CELL→AP→RES→records 路径通过；2 步未收敛 |

两次均为原配置支持的后端，未更改 AP 或模型。ASE 成功路径的初始 CELL 哈希与导出文件一致，
证据见 [ASE 真实记录](stage3.3/native-ase-verification.json)。
[Symmetrix 超时记录](stage3.3/native-verification.json)及各自 AP 日志保留。
Symmetrix 日志出现 CELL 读取与 TorchScript 准备警告，但无有效终态，确切耗时原因仍需独立定位；
不能将其直接归因于 CELL 格式，亦不能宣称该后端已完成本轮真实验收。

固定一次尝试的控制运行可能显示 DONE，只表示尝试预算执行完毕；两次真实检查的 converged 均为 0，
不把 executor 返回成功、进度 DONE 或 AP 返回 0 当作科学收敛。

### 14.5 最简单的调用示例

在项目根目录使用 `.Structure-search`。先生成并导出（目标目录必须不存在）：

```python
from pathlib import Path
from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources, export_candidates

root = Path("/home/taokuijun/packages/TCSP")
resources = TCSPResources(
    database=root / "data/data.csv",
    template_dir=root / "data/mixed_data4",
    embeddings=root / "data/matscholar-embedding.json",
    model_dir=root / "BERTOS/trained_models/ICSD_CN",
    tokenizer_dir=root / "BERTOS/tokenizer",
)
result = TCSPGenerator(resources).generate("SrTiO3", topn=1)
paths = export_candidates(
    result["candidates"], Path("data/tcsp_export_example/SrTiO3/generation"),
)
# 需要人工查看来源时，改用另一个新目录并传 save_metadata=True。
```

随后用**已有** CLI 的 input_candidates/replay（此命令执行真实弛豫）：

```bash
/home/taokuijun/.Structure-search/bin/cryox run \
  --formula SrTiO3 \
  --input-candidates data/tcsp_export_example \
  --num-structures 8 \
  --backend ase --model data/model/2023-12-03-mace-128-L1_epoch-199.model \
  --run-dir data/tcsp_replay_control_example \
  --output-dir data/tcsp_replay_structures_example
```

这里不传 generator=tcsp，不使用阶段 4 新选项，也不需要 JSON 或 library.json。
导出路径指向具体 formula/generation；input_candidates 指向其上层根目录。
其他公式的任务目录应按现有 normalize_formula 命名，但传给 TCSP 的原始检索公式不变。
已完成运行使用 cryox resume，不重新导出到已有目录。

### 14.6 阶段结论与剩余范围

3.3 的完成标准已满足：8 个结构准确导出、默认仅 CELL、两种模式一致、无 metadata 的原 replay Mock 验收通过，
AIRSS/Workflow 回归不变；可以进入阶段 4 的统一准备入口工作。
这不等于所有真实弛豫已收敛或所有后端均已生产验收，Symmetrix 超时仍需另行定位。
metadata 不被 Workflow 保存/透传，通用 Generator 注册、CLI 算法选择、生成侧预算/取消和其他算法接入均未实施。

## 15. 阶段 4：统一 Generator 配置、注册与 Workflow 正式集成

2026-11-06，在 `.Structure-search` 中实施。延续第 13、14 节简化约定：
**CELL 是交接内容，模板来源/评分/替换 JSON 是可选附件，不要求 library.json。**
本节为阶段 4 的当前接口；前文“尚未注册”等陈述是各阶段的历史边界。

### 15.1 4.1：专属 YAML 配置

新增 [config/generators.py](../../src/cryoxplorer/config/generators.py) 和包内目录
[config/](../../src/cryoxplorer/config/README.md)，采用已有 PyYAML 解析，不引入配置框架；YAML 迁移与验证见第 15.9 节。

| 设置 | 规则 |
| --- | --- |
| 默认 Generator | airss，保持原默认行为 |
| 自动配置 | 根据名称读 src/cryoxplorer/config/airss.yaml 或 tcsp.yaml，与启动目录无关 |
| 自定义路径 | --generator-config FILE；相对 resource_root 相对于 YAML 所在目录解析 |
| AIRSS | 当前 YAML 为 {}；默认文件不存在仍按原 seed/AP search 行为执行；显式指定文件不存在则报错 |
| TCSP | resource_root 必须提供，解析为现有 TCSPResources 的五个路径；缺文件/目录时明确报错 |
| topn | 正整数，不接受布尔；Python 默认 5，仓库 tcsp.yaml 显式设为基准使用的 1；是模板化学式数量 |
| save_metadata | 布尔，默认 false；不能改变 CELL 字节或主流程行为 |
| 公共参数 | formula、generator、backend、model、预算、线程等继续由 CLI 管理，写入 YAML 会被拒绝 |

配置文件必须为 YAML mapping，拒绝未知字段。运行预检后把解析后的有效值与必需资源哈希写入既有 run.json/spec，
resume 不重新读取原 YAML，也不因其移动、修改或删除而改变运行。
input_candidates 不运行 Generator、不读取默认专属配置；若显式同时提供 generator-config，报错解释其不适用，避免静默忽略。

### 15.2 4.2：统一准备接口及原式保留

[registry.py](../../src/cryoxplorer/generation/registry.py) 延迟选择算法，返回简单字典：

```python
prepare_generator(name, formula, template, workdir, config=None)
# AIRSS: {"kind": "seed", "seed": Path(...)}
# TCSP:  {"kind": "candidates", "cells": [Path(...)], "resource_sha256": {...}}
```

AIRSS 仍调用原 prepare_seed；真正随机生成仍交给 AP search/buildcell。
TCSP 的 [preparation.py](../../src/cryoxplorer/generation/tcsp/preparation.py) 只解析资源路径、
调用 TCSPGenerator.generate，并调用第 14 节的 export_candidates；没有复制生成算法或 CELL 转换。
TCSP 的 topn、资源目录和 save_metadata 留在专属 adapter，Workflow 只识别 seed/candidates 两种准备能力。
未选择 TCSP 时 registry/CLI 不导入其包，更不加载 torch、Transformers 或 BERTOS 模型。

inputs.read_inputs 仅在直接候选生成时保存 original_formula；规范化 formula 用作目录/任务键，
generation_formulas 保存原始检索输入。例如 Sr1Ti1O3 的目录为 SrTiO3，但传给 TCSP 的仍是 Sr1Ti1O3。
同一次请求中若不同原式规范化成同一键，明确拒绝并要求分别提交，避免静默挑一个原式。
AIRSS 和外部 replay 的原有输入去重规则不变。

### 15.3 4.3：正式数据流与 generate-only

```text
CLI run：公共设置 + 名称自动选择的专属 YAML
 → prepare_run：冻结有效配置、原式、模型/数据库/词表等必要资源哈希
 → 原 local/Slurm executor → 原 formula worker（单写入者锁）
 → seed：原 AIRSS/AP search/buildcell
   candidates：一次有界 TCSP 生成 → 原 export_candidates → 冻结 CELL
 → 原 Workflow 的候选切片、停止判断和工作区恢复
 → 原 AP relax → 原 records intent/终态提交
```

没有新增调度器、DAG、阶段状态机、TCSP 专属提交机制，也没有 CLI/Slurm 中的算法分支。
workflow.py 只按准备能力交接；ap.py 增加通用 prepare 命令分支，复用其已有进程组监控，
不改动 AP search/relax 的原命令选项或任何优化器/计算器。

有限候选 generate-only 直接沿用同一循环与 GENERATED 提交，不启动 AP 弛豫；
成功计数仍为 0。原 AIRSS generate-only 仍使用 AP build-only。
已生成运行继续可作为 input_candidates 来源；外部 replay 原先的路径扫描/哈希/恢复逻辑保持不变。
本地与 Slurm 都运行同一 formula worker，Slurm 无需识别 TCSP。

### 15.4 4.4：冻结、恢复和受控失败

- 每个 formula 在控制目录 `.preparing/` 中准备。全部 CELL 校验通过后，最后原子写 prepared.json，
  再原子改名 `.prepared/`；后续批次消费 `.prepared/candidates/*.cell`，不调用生成算法。
- prepared.json 是**内部必要运行检查点**，只保存 CELL 顺序/内容哈希、运行归属及必要科学资源哈希；
  不包含模板评分/替换附件，也不要求用户提供清单。它与既有 run/batch 检查点配合，不是独立候选库系统。
- 基础模型、词表、数据库和嵌入文件在 run 预检时哈希；准备 child 前后核对资源文件集合和内容。
  不复制/全量哈希约 6.1 GB 的模板目录，选中模板由原核心在生成期间校验并记录哈希。
  恢复时核对冻结的 CELL、使用过的资源、配置归属和已提交记录关联。
- records 沿用原格式及提交器，仅在候选记录附加 preparation_hash 关联内部快照；
  这是运行快照引用，科学候选内容仍由 input_sha256 标识，不把 chunk_size 等执行参数当作结构身份。
- 成功准备后、改名前中断：恢复可直接完成改名，不重新生成。未写成功检查点的中断/失败准备可重试。
  已有提交却丢失快照时拒绝重生成；CELL、资源或检查点损坏时明确 FAILED，不静默覆盖。
- 复用 ap.execute 的既有会话/进程组、CPU 环境、SIGTERM→SIGKILL 清理和日志。公共 candidate_timeout
  对整次准备适用一次，同时受剩余 time_budget_seconds 限制；不会按 chunk_size 放大准备时限。
  因此阶段 3.2 的直接科学 API 仍无子进程依赖，只有正式 Workflow 为有界运行启动同环境的准备 child。
- 准备取消或总预算不足：STOPPED/interrupted 或 time_budget；生成超时、异常、空候选：FAILED，
  attempted 仍为 0，详情保留 FORMULA/generation.log。成功冻结后 AP 的停止/恢复沿用原逻辑。
- topn 不限最终候选数。有限库不足时只消费一次：有成功目标且未达到则 STOPPED/inputs_exhausted；
  无成功目标则 DONE/inputs_exhausted。达到尝试预算不等于达到成功目标。

可选 JSON 附件位于控制目录 FORMULA/.prepared/candidates，与 CELL 同名；不进入 records、不影响冻结哈希，
删除或损坏也可恢复。公开结构仍仅经原 records 提交到 formula/{generation,generation-orig,relax/backend/run_id}。
尚未消费的候选保留在内部冻结目录，不提前发布到公开 generation；没有必需的 library.json 或 metadata 透传。

### 15.5 4.5：实际验证与证据

本节保留 2026-11-06 的 JSON 版本验收；当前 YAML 迁移的独立验证见第 15.9 节。

配置子阶段先通过 10 项测试；最初 registry/Workflow/CLI/导出受影响检查通过 51 项。
最终受影响完整回归 **177 passed**（124.37 秒），见 [最终回归日志](stage4/release-regression-tests.log)，包含配置、自动生成、AIRSS、
TCSP 核心/导出、replay、records、CLI、本地 CPU/取消、Slurm、AP 缓存、弛豫配置及进度。
专项测试均使用临时资源、stub 氧化态推理和 Mock AP，不读取生产模型或实验结构。
覆盖默认/自定义 JSON、公共参数拒绝、8 候选顺序与组成、分批、耗尽、成功目标/预算区分、
metadata 字节一致、generate-only、原 replay、恢复不重算、SIGTERM、准备超时、总预算、
成功准备提交间隙、资源集合变化、损坏快照/CELL及快照丢失。

**真实 TCSP 模型推理 + Mock AP，绝非真实弛豫**：显式 opt-in 的
[test_tcsp_workflow.py](../../tests/integration/test_tcsp_workflow.py) 在最终代码上 **1 passed**（50.36 秒）。
在 `.Structure-search` 用 cryox run --generator tcsp 自动读 src/cryoxplorer/config/tcsp.json，并另测自定义 JSON：
默认关闭 metadata/chunk_size=3，以及开启 metadata/chunk_size=5。
两次各生成 8 个 SrTiO3/topn=1 候选，CELL 字节逐一相同；全部进入 AP relax Mock 和 records，
resume 没有第二次准备，未读取 seed 或 metadata。8/8 组成/物种/顺序与 3.1 一致，
晶格最大差 4.8184022592544124e-17 Å，周期分数坐标最大差 2.220446049250313e-16，容差 1e-8。

[独立科学对照](stage4/scientific-comparison-20261106/comparison.json)再次调用已提取核心，
确认模板检索/筛选、全部氧化态预测、候选数、评分/替换、顺序、物种与结构全部通过。
[最终 CLI 集成日志](stage4/final-native-cli-tests.log)及 stage4/final-native-cli-validation-20261106/ 保留完整 Mock 记录；
[科学对照日志](stage4/scientific-comparison.log)记录本轮推理约 19.74 秒（不含前置校验）。
[阶段汇总](stage4/summary.json)记录最终源码哈希、测试和验证边界；[完整性记录](stage4/integrity.json)确认依赖包及 24 个基准文件不变。
未重新运行真实 AP 物理弛豫；第 14.4 节的 ASE 两步 NONCONVERGED 与 Symmetrix 超时边界仍成立，
不把 Mock CONVERGED 或工作流 DONE 当作物理收敛。

可重复执行（集成测试会读取本地资源；默认跳过）：

```bash
OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
/home/taokuijun/.Structure-search/bin/python -B -m pytest -q \
  tests/unit/test_generator_config.py tests/unit/test_generator_workflow.py

CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
/home/taokuijun/.Structure-search/bin/python -B -m pytest -q tests/integration/test_tcsp_workflow.py
```

### 15.6 完整 CLI 示例

在项目根目录激活 `.Structure-search`。以下 run 示例会执行真实计算，请使用不存在的输出/控制目录。
假定本地 AP/buildcell（AIRSS）及下述已有模型可用：

```bash
source /home/taokuijun/.Structure-search/bin/activate
cd /home/taokuijun/airss-benchmark

# AIRSS：不传 --generator 也完全相同，专属配置默认 {}。
cryox run --generator airss --formula Si --seed-cell ref_seed.cell \
  --num-structures 20 --chunk-size 4 \
  --backend ase --model data/model/2023-12-03-mace-128-L1_epoch-199.model \
  --run-dir data/phase4-airss-control --output-dir data/phase4-airss-structures

# TCSP：自动读 src/cryoxplorer/config/tcsp.yaml；不需要 seed-cell、手工导出或 input-candidates。
cryox run --generator tcsp --formula SrTiO3 \
  --num-structures 20 --chunk-size 3 \
  --backend ase --model data/model/2023-12-03-mace-128-L1_epoch-199.model \
  --run-dir data/phase4-tcsp-control --output-dir data/phase4-tcsp-structures
```

自定义时，例如将以下 YAML 保存为 src/cryoxplorer/config/tcsp-custom.yaml：

```yaml
resource_root: /home/taokuijun/packages/TCSP
topn: 1
save_metadata: true
```

```bash
cryox run --generator tcsp --generator-config src/cryoxplorer/config/tcsp-custom.yaml --formula SrTiO3 \
  --num-structures 20 --backend ase \
  --model data/model/2023-12-03-mace-128-L1_epoch-199.model \
  --run-dir data/phase4-custom-control --output-dir data/phase4-custom-structures

# 仅生成：相同 records 流程提交 GENERATED，不运行弛豫。
cryox run --generator tcsp --formula SrTiO3 --generate-only --num-structures 20 \
  --backend ase --run-dir data/phase4-generate-control --output-dir data/phase4-generated

# 原 replay：从生成运行的公开 generation 读取，无需 Generator 专属 JSON。
cryox run --formula SrTiO3 --input-candidates data/phase4-generate-control \
  --num-structures 20 --backend ase \
  --model data/model/2023-12-03-mace-128-L1_epoch-199.model \
  --run-dir data/phase4-replay-control --output-dir data/phase4-replayed

cryox resume data/phase4-tcsp-control
```

需要 Slurm 时，在相同 run 命令追加 --executor slurm、实际队列参数和 CPU 配额；
--dry-run 只冻结配置/生成脚本预览，不启动 TCSP 或 AP。已验证生成的 Slurm 脚本本地调用同一 worker；
本轮没有向真实集群提交作业。

### 15.7 修改范围与剩余限制

| 文件 | 实际范围 |
| --- | --- |
| config/__init__.py、config/generators.py、config/*.yaml | 小型 YAML 读取/校验、同名默认选择和示例 |
| generation/registry.py、tcsp/preparation.py | seed/candidates 注册与专属资源适配 |
| generation/worker.py、generation/frozen.py | 一次受控准备、原子冻结及内容/资源校验 |
| cli.py、inputs.py、workflow.py | 公共选择参数、原式保留、复用 replay/GENERATED 的交接 |
| ap.py | 复用进程监控运行通用准备 child；原 AP 弛豫命令不变 |
| 新增 unit/integration 测试、架构/变更文档及本报告 | 实际验收和可复现命令 |

未修改 TCSP core.py、bertos.py、export.py、AIRSS prepare_seed、records 提交器、依赖或原始 TCSP/3.1 数据。
阶段 4 的配置、正式选择、自动桥接、有限耗尽、恢复与受控失败已实现；未提前增加 MatterGen、CrystalFlow。

剩余边界：模板在真正被选中/读取时冻结，不复制整个外部模板库；可选来源 JSON 不公开透传；
准备不是流式生成，一次导出全部候选，失败前未成功冻结的推理会在显式 resume 时重做。
公共 candidate_timeout 同时约束整次准备，较大资源请求需用户显式调整；CLI generate-only 的预检仍沿用 AP launcher 存在校验，
但有限候选模式不会执行它。默认 YAML 位于 cryoxplorer.config 包内并随包分发；外部部署需配置可用资源路径。
真实集群调度与更多体系的科学有效性未在本轮验收，Symmetrix 已知超时不归因于 TCSP。


### 15.8 配置目录合并（2026-11-07）

按新的管理约定，将根目录 configs/ 的 airss.json、tcsp.json 和说明合并到 src/cryoxplorer/config/，
删除空的根 configs 目录。默认读取配置模块同目录下的同名 JSON，不依赖工作目录或仓库布局；
pyproject.toml 将 JSON 声明为 cryoxplorer.config 的包数据。
--generator-config 自定义路径及相对 resource_root 解析规则不变，已有 run/resume 继续使用冻结的有效配置。
仅迁移配置文件位置，不修改配置值、依赖版本或生成算法；此前阶段 4 验证工件保留原样。

本次验证：配置、Workflow CLI 与通用 CLI 共 24 项测试通过；在临时副本离线构建 wheel，
确认两个 JSON 均包含于包内，并在项目外解包环境成功读取默认配置。未安装依赖或重新运行科学计算。


### 15.9 Generator 参数文件迁移至 YAML（2026-11-07）

将 config/airss.json、tcsp.json 替换为同目录 airss.yaml、tcsp.yaml，删除旧默认参数 JSON，配置值不变。
按算法名自动读取 .yaml；--generator-config 仍可指定其他路径，相对资源目录仍相对于配置文件解析。
使用现有 PyYAML 6.0.3 的 safe_load，并在项目依赖声明加入 PyYAML>=6.0；没有安装或升级环境。
支持注释和空配置，保留参数类型/范围、未知字段和公共参数禁止覆盖校验；无效 YAML 和不安全标签明确报错。
旧阶段验证工件保留原样，不迁移 run.json、prepared.json、metadata 或结果 JSON；
已有 resume 继续使用被冻结的有效配置，不依赖旧 JSON 参数文件是否存在。
包数据模式同步为 *.yaml，默认配置会随 wheel 分发。生成算法、资源和 Workflow 执行逻辑不变。

本次验收：配置、自动生成/Mock AP、恢复/取消、Workflow/CLI 和 Slurm 共 **82 passed**（98.98 秒），
见 [YAML 回归日志](yaml-config-20261107/pytest.log)。离线构建 wheel 并确认仅打包新的默认 YAML，
在项目外的解包环境成功读取 AIRSS/TCSP 默认配置；构建前后全部已安装包版本一致。
本轮未重新运行真实 BERTOS 模型推理或物理弛豫；TCSP 流程回归使用临时模板与 stub 氧化态推理。


### 15.10 数量选项更名（2026-11-07）

按用户明确要求，仅将公共 CLI --stop-after-attempts 更名为 --num-structures，--chunk-size 保持不变。
不实施此前讨论的其他参数调整，也不改变算法或数量计数：新参数仍为每个 formula 的固定处理上限，
内部保存为 max_attempts，失败计数与有限候选耗尽行为不变，不保证得到该数量的有效/收敛结构。
示例 `--num-structures 2000 --chunk-size 100` 正常无中断时分 20 批处理；TCSP 有限候选可更早耗尽。
旧拼写不再接受，现有脚本/测试/当前示例同步更名；既有运行的冻结参数、schema 与 resume 不迁移。

本次验证：35 项 CLI/输出布局/Slurm 回归及 1 项 TCSP 自动配置 CLI Mock 检查通过；
脚本语法与差异空白检查通过，没有运行真实模型推理、结构生成或弛豫。


### 15.11 简化数量配置：默认 1（2026-11-07）

按用户明确要求，公共 CLI 删除 --target-successes 和 --max-attempts，--num-structures 默认 1，
保留复数选项名与原 chunk-size。新 CLI 运行不再隐式使用 500 个成功目标或 10000 次上限，
RunOptions 缺省同步为 target_successes=None、max_attempts=1；普通、纯生成和 replay 均按固定次数执行。
结构失败/不收敛仍占次数，不为追求成功数自动补算。TCSP 仍先准备原生候选集，默认只消费一个。
内部字段及旧成功目标循环保留，以原样恢复历史冻结运行；不修改既有 JSON 或结构。
run_local.sh 同步只保留 NUM_STRUCTURES=1，相关 CLI、输出、恢复及 Slurm 测试同步更新。
此前章节的默认成功目标描述为历史版本，当前用户入口以本节为准。

验证结果：CLI、Workflow、输出布局、Slurm、本地执行与进度共 **73 passed**（21.10 秒），
另有 TCSP 默认数量的自动 YAML CLI Mock 检查 **1 passed**；
[回归日志](default-count-one-20261107/pytest.log)。默认纯生成、弛豫和 replay 均只处理一个，
非收敛不补算、完成后恢复不重算；历史成功目标运行的恢复回归继续通过。
脚本 bash -n 与 git diff --check 通过，未运行真实结构生成或弛豫。

## 16. 公共执行接口与独立生成机制适配（2026-11-07，当前）

按用户最终实施方案调整。第 15 节保留演化记录；此前默认数量 1、YAML topn、
max_attempts/target_successes/time_budget_seconds 等描述不作为新建运行的接口约定。
本次未改 AIRSS seed 科学内容、buildcell、TCSP core/BERTOS/替换/导出、RES 校验或结果提交算法。

### 16.1 实际参数及数量语义

| 参数 | AIRSS | TCSP |
| --- | --- | --- |
| --num-structures N | 生成尝试数，缺省 1，失败计数，不补足有效结构 | 最多保留 N 个，缺省全部；先原生生成，再按原顺序截取 |
| --topn N | 显式提供时报不适用 | 默认 10，控制模板化学式数，不等于结构数；不再从 YAML 读取 |
| --chunk-size | Workflow/AP 每批数量 | 冻结候选后的处理/提交批量，不进入原生搜索 |
| --candidate-timeout | 保持 AP 整批时限＝值×批量 | 整次候选准备使用一次该时限；后续 AP relax 仍按批量计算 |
| --max_running_time | 每个 formula 的累计秒数预算 | 同左，包括候选准备与后续处理 |
| --seed-cell | 显式覆盖 airss.yaml 的 seed_cell | 不要求 seed |

--max-attempts、--target-successes、--stop-after-attempts 不恢复；--time-budget-seconds 不再接受。
Python RunOptions 只保留 num_structures、chunk_size、candidate_timeout、max_running_time，
新 run.spec 不再写入三个旧停止/时间字段。AIRSS 缺省次数在预检解析为 1，TCSP/replay 缺省为 None（有限候选全部）。
执行与记录仍以候选尝试为单位，不进行结构去重，也不把流程 DONE 当作物理收敛。

### 16.2 资源 YAML 与唯一解析位置

默认从 cryoxplorer.config 同目录读取同名 .yaml，显式 --generator-config 可覆盖路径。

```yaml
# airss.yaml
seed_cell: /home/taokuijun/airss-benchmark/ref_seed.cell
```

相对 seed_cell 按 YAML 所在目录解析，显式 --seed-cell 则按用户调用目录解析；
选择的绝对路径与 seed 字节/哈希均冻结。buildcell 的 SYMMOPS/NFORM/SLACK/COMPACT 仍只在 seed 文件定义。
空/缺失默认 AIRSS YAML 仍可使用工作目录 ref_seed.cell，显式指定不存在的 YAML 会报错。

```yaml
# tcsp.yaml
resource_root: /home/taokuijun/packages/TCSP
database: data/data.csv
template_dir: data/mixed_data4
embeddings: data/matscholar-embedding.json
model_dir: BERTOS/trained_models/ICSD_CN
tokenizer_dir: BERTOS/tokenizer
save_metadata: false
```

resource_root 的相对值按 YAML 目录解析，其他路径统一相对 resource_root；绝对路径和 ~ 路径直接解析。
[config/generators.py](../../src/cryoxplorer/config/generators.py) 的 tcsp_resource_paths 是唯一布局/解析/校验实现，
配置读取、资源哈希与 TCSPResources 创建均复用它。旧资源根目录配置的布局缺省只在此保留，不新增资源框架。
YAML 不接受 topn；CLI 的有效 topn 冻结到 generator_config，恢复不会重新读取当前 YAML 或使用新默认值。

### 16.3 候选截取、进度与 Slurm

[tcsp/preparation.py](../../src/cryoxplorer/generation/tcsp/preparation.py) 先调用原核心生成完整候选，
再对列表截取前 N 项；原函数 export_candidates 只导出保留项。内部 prepared.json 保留原生 generated_count，
entries 列表只包含保留的 CELL，不需要可选 metadata。无候选仍沿用原明确失败语义，不制造结构。
因此数量限制不会提前减少 TCSP 搜索/推理成本；成功准备并冻结后不会因后续分批或 resume 再生成。

Workflow 用同一个 formula 循环：AIRSS 达到次数后 DONE/count_reached；新有限候选消费完毕后 DONE/inputs_exhausted。
TCSP 原生 8 个候选、N=3 时只导出/冻结/处理前 3 个；N=20 或未指定时全部保留 8 个，不补造到 20。
准备完成即把实际 candidate_count 写入可重建进度缓存；进度从未知/请求上限更新为真实保留数量。
进度缓存只用于显示，Slurm 完成判断重新验证 records 与实际冻结库数量，不能用可选 JSON 或缓存宣称的完成数决定跳过。

[slurm/execution.py](../../src/cryoxplorer/slurm/execution.py) 对自动 TCSP 与外部 replay 均识别有限候选耗尽，
修正此前“只识别 mode=replay，TCSP 8/20 完成后可能再次提交”的分支遗漏。
本地/Slurm 仍使用原 worker、CPU 槽位、批次与进程清理，不增加算法专属调度路径。

### 16.4 纯生成与历史恢复

- CLI 纯生成只建立原线程预算所需的轻量配置，不检查弛豫模型。AIRSS 仍使用 AP build-only，
  但不准备 Symmetrix 缓存；TCSP 只运行同环境准备 child，不要求 AP executable，其 launcher/hash 可为空。
- 正常弛豫继续验证 AP、模型和资源；原 AP search/relax 命令、计算器和优化器不重写。
- --max_running_time 沿用原每个 formula 累计预算、取消与恢复时间规则，没有新增 preparation_timeout。
- 新运行不采用旧成功目标；已有 schema-2 run 仍只读其原 max_attempts/target_successes/time_budget_seconds，
  保留原停止优先级。数量字段读取仅为既有冻结格式的局部兼容，不新增 legacy API 或执行分派。
- 历史 TCSP 恢复时不按新数量字段重新截取、不使用新 topn 默认值，不改写 run.json 或成功准备的 CELL。
  未成功提交准备检查点的工作仍按原机制可重试；已成功冻结的准备直接复用。

### 16.5 使用示例

从项目根目录激活 .Structure-search，使用不存在的新控制/结构目录：

```bash
source /home/taokuijun/.Structure-search/bin/activate
cd /home/taokuijun/airss-benchmark

# AIRSS：每个 formula 尝试 1000 次，每批 100 次，seed 默认来自 airss.yaml。
cryox run --generator airss --csv data/csp_csv_tcsp/formulas.csv \
  --generate-only --num-structures 1000 --chunk-size 100 \
  --run-dir data/airss-execution-example/.workflow/generate \
  --output-dir data/airss-execution-example

# TCSP：topn 缺省 10，未指定数量时保留所有候选；此例显式用已验证的 topn=1。
cryox run --generator tcsp --formula SrTiO3 --topn 1 --generate-only \
  --max_running_time 600 \
  --run-dir data/tcsp-execution-example/.workflow/generate \
  --output-dir data/tcsp-execution-example

# TCSP：最多保留前 3 个候选，然后由原 AP/ASE 弛豫。
cryox run --generator tcsp --formula SrTiO3 --topn 1 --num-structures 3 \
  --chunk-size 2 --backend ase \
  --model data/model/2023-12-03-mace-128-L1_epoch-199.model \
  --run-dir data/tcsp-relax-example/.workflow/run \
  --output-dir data/tcsp-relax-example
```

第三条执行真实弛豫；本次回归不以真实 AP 优化替代 Mock。已有运行继续 cryox resume RUN_DIR，无需重传 YAML/topn。

### 16.6 验证范围与剩余边界

本次测试包含 AIRSS 默认次数、指定次数、失败计数与分批；TCSP 原生生成后不截取/截前 3 个/候选不足，
保留文件数量、模板顺序、进度数量、纯生成无 AP、本地 worker、Slurm 不重复提交、准备超时/总预算、
SIGTERM 恢复、成功准备提交间隙、历史 root-only 资源配置和旧停止优先级。
旧配置文件被删除或改坏后，已有冻结运行仍恢复；可选 metadata 缺失/损坏不影响主流程。

真实 BERTOS/TCSP 的 opt-in CLI 集成使用 --topn 1，再次与 3.1 的 8 个 SrTiO3 候选对照，
metadata 关闭/开启和 chunk=3/5 的 CELL 字节一致、顺序/组成一致，后续仅运行 Mock AP。
证据在 [本轮验证目录](execution-parameters-20261107/README.md)。

剩余边界：TCSP 截取发生在完整原生生成之后；未提交的准备中断仍需重试。
默认 topn=10 已验证配置/传参和临时模板路径，但未对外部库的全部模板分支做科学验收；
原已知错误回退/非法结构拒绝保持不变。真实 Slurm 集群及真实 AP 收敛未在本轮运行，既有 Symmetrix 超时问题不归因于 TCSP。


最终受影响回归 **205 passed**（166.42 秒），真实 TCSP 推理＋Mock AP CLI 集成 **1 passed**（63.57 秒）。
两种 metadata 模式的 8 个原始 SrTiO3 候选最大晶格误差 4.8184022592544124e-17 Å、
最大周期分数坐标误差 2.220446049250313e-16，均远小于 1e-8 容差。
[完整性记录](execution-parameters-20261107/integrity.json)确认四个科学核心源码、六个结果校验/提交函数、
全部已安装包版本及 24 个原始基准文件不变；[实施汇总](execution-parameters-20261107/summary.json)保存最终源码哈希。
自定义旧 YAML 中的 topn 需删除，改由 CLI 指定；已有冻结运行直接 resume，无需修改其文件。


## 17. AIRSS / TCSP 任务进度展示优化（2026-11-08）

本节仅调整展示及其必要缓存信息，不改变第 16 节的数量、停止、冻结/恢复或科学计算行为。

| 场景 | 显示方式 |
| --- | --- |
| AIRSS 纯生成 | 已完成尝试 / num_structures；独立显示成功生成与失败次数；批次活动 Spinner |
| AIRSS 生成＋弛豫 | 尝试进度、生成候选数、生成失败、未收敛/无效及收敛数量分开 |
| TCSP 准备 | Spinner + 正在准备候选 + formula + topn + 阶段用时；无 0/?、百分比、速度、ETA |
| TCSP 冻结后 | 按实际保留 candidate_count 显示提交/弛豫处理；num_structures 不作为准备分母 |
| Replay / 冻结恢复 | 已知候选处理进度 / 校验冻结候选；不误标随机生成或重新准备 |
| 多 formula | 已结束包括 DONE/FAILED/STOPPED；各状态分别统计；总数尚有未知时隐藏累计结构百分比 |

实现复用 Rich Live/Progress/Spinner 和现有轮询，未添加框架、心跳线程或模型加载。
Workflow 的可选 activity 仅含 name、started_at、batch_size；只写 progress.json，新增阶段快照不发布结果。
终态清除活动，失败/停止不继续动画。首批新结果前隐藏零速度；普通终端阶段变化即时输出，--no-progress 静默。
本地保留 worker STOPPED；Slurm 可选 display_status 只用于 UI，JSON 原 status 和重复提交保护保持不变。
旧缓存没有活动信息时明确显示阶段未上报，不推断模板级进度。

验证环境 `.Structure-search`，相关回归 **161 passed（193.14 秒）**，覆盖进度、Workflow、CLI、
本地执行、Slurm、records、输出布局、TCSP 生成适配及 CELL 导出。测试使用临时资源、假推理与 Mock AP，
不代表本轮执行了真实 BERTOS、真实弛豫或真实 Slurm 集群任务。
[测试及核对记录](progress-display-20261108/README.md)包含命令、日志和源码/函数/依赖完整性结果。
AIRSS、TCSP core/BERTOS/preparation/export、AP、Slurm 提交源码与结果收集/校验/提交函数均未改变。

剩余限制：AP 批次内仅显示活动，已完成计数在结果提交后更新；准备没有内部百分比。
旧 worker 需后续正常启动新进程才会上报活动；强杀仍由既有锁和调度状态发现，本轮不重启生产任务。
