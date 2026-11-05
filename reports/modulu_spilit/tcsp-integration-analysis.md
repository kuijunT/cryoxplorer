# TCSP 2.0 结构生成模块提取与集成分析

分析日期：2026-11-05。阶段：源码分析与方案设计，未实施提取或集成。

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
