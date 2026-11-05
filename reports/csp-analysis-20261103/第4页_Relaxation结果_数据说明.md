# 第4页：Structure Relaxation Results 数据说明

本次以 `随机结构搜索结构总结_统一字体_补充第3页Generation结果.pptx` 为输入，仅修改第4页。原文件与其余所有 ZIP 部件保持不变。输出为 `随机结构搜索结构总结_统一字体_补充第4页Relaxation结果.pptx`。

## 结果与统计口径

| 等级 | 总 formula | Generation 成功 | Relaxation 成功 | 匹配率 G → R | 提升（百分点） | 新增成功 | 流失成功 | 未知 |
|---|---:|---:|---:|---|---:|---:|---:|---:|
| L1 | 45 | 24 | 42 | 53.33% → 93.33% | +40.00 | 18 | 0 | 0 |
| L3 | 45 | 10 | 25 | 22.22% → 55.56% | +33.33 | 15 | 0 | 0 |
| L5 | 44 | 1 | 7 | 2.27% → 15.91% | +13.64 | 6 | 0 | 0 |
| L8 | 44 | 0 | 1 | 0.00% → 2.27% | +2.27 | 1 | 0 | 1 |

两阶段按同等级、规范化 formula 和同一 MP 参考结构配对。任一候选成功即该 formula 成功。Generation 为初始候选；Relaxation 仅包括 CONVERGED 终态。两阶段均以全部 formula 为成功率分母，与第3页一致。候选数量不同，不能将公式级改善解释为所有初始候选均已成功收敛。

新增成功 = Relaxation 成功集合减去 Generation 成功集合；流失成功 = Generation 成功集合减去 Relaxation 成功集合。两者必须分别计算。本次新增 40，流失 0，所以成功总数从 35 增至 75，总成功率从 19.66% 升至 42.13%，净增加 22.47 个百分点。

L1 新增最多（18），成功率提升也最大（40.00 个百分点）；L3 新增15、提高33.33个百分点。L5、L8弛豫后分别为15.91%、2.27%，说明弛豫后仍有明显匹配困难。这里是观察结果，不能仅据此断言困难来自某种特定结构机制。

L8 的 CeCu3Mn4O12 没有可评价的已收敛候选，记为 unknown，不作为真正匹配失败。L8 为 1 成功、42 失败、1 未知；成功率仍为 1/44，而非 1/43。没有将缺失记成零。其余等级没有未知。

匹配判据沿用此次 CLI 的 StructureMatcher.get_rms_dist 路径（ltol=0.2、stol=0.3、angle_tolerance=5°），与第3页相同；此页不重新执行结构匹配。归一化位移不是 Å。不能混用旧分析中 fit() 的最大位移判据或包含未收敛终态的结果。特别是 K3MnO4 的代表候选 RMS=0.23694、最大位移=0.38982，在当前 CLI 口径下成功，不应宣称它满足其他更严格判据。

## 真实新增案例与图片预留

预留3个弛豫结构图区域，不生成图片。选择L3、L5、L8各一例覆盖三个等级；L1的改善已在主表和结论突出。每个案例不仅公式级初始全未命中，选中的同一个候选ID也经过初始 False → 已收敛终态 True 的核查。代表候选从该 formula 的终态命中中按最小 RMS 选取。

### L3 · SnS · mp-2231

- 候选：`SnS-261013-192602-3d41e0`。Generation 该 formula 无命中；Relaxation 共 11 个候选命中。
- 该终态归一化 RMS：0.136565；最大位移：0.192437。
- 后续可插入的真实弛豫结构：[RES](/home/taokuijun/airss-benchmark/reports/matching/20261103-104209-L1-L3-L5-L8-both/L3/structures/relax/SnS/SnS-261013-192602-3d41e0.res)。
- 对应参考：[CIF](/home/taokuijun/airss-benchmark/data/benchmark/CSPbenchmark/references/L3/ref_SnS.cif)。

### L5 · Li2NiO2 · mp-19183

- 候选：`Li2NiO2-261031-001250-79b3c8`。Generation 该 formula 无命中；Relaxation 共 6 个候选命中。
- 该终态归一化 RMS：0.013494；最大位移：0.020492。
- 后续可插入的真实弛豫结构：[RES](/home/taokuijun/airss-benchmark/reports/matching/20261103-104209-L1-L3-L5-L8-both/L5/structures/relax/Li2NiO2/Li2NiO2-261031-001250-79b3c8.res)。
- 对应参考：[CIF](/home/taokuijun/airss-benchmark/data/benchmark/CSPbenchmark/references/L5/ref_Li2NiO2.cif)。

### L8 · K3MnO4 · mp-19140

- 候选：`K3MnO4-261031-103440-02fdc6`。Generation 该 formula 无命中；Relaxation 共 2 个候选命中。
- 该终态归一化 RMS：0.236939；最大位移：0.389822。
- 后续可插入的真实弛豫结构：[RES](/home/taokuijun/airss-benchmark/reports/matching/20261103-104209-L1-L3-L5-L8-both/L8/structures/relax/K3MnO4/K3MnO4-261031-103440-02fdc6.res)。
- 对应参考：[CIF](/home/taokuijun/airss-benchmark/data/benchmark/CSPbenchmark/references/L8/ref_K3MnO4.cif)。

## 弛豫参数依据

页面简洁显示 `fmax = 0.1 eV/Å | steps = 200`。其中 steps 表示最大优化步数（CLI `--max-iterations`），不代表所有候选都恰好执行200步。已核查全部178个formula的记录：L1/L3读取历史各formula的run.json中AP命令，L5/L8读取指定run.json中的统一relaxation设置，均为0.1和200。逐formula依据见 `slide4_relaxation_parameters.csv`，原始记录散列保存于验证JSON。

## 数据与验证

源数据：`../matching/20261103-104209-L1-L3-L5-L8-both/{L1,L3,L5,L8}/matches.csv`、`summary.csv`、`inputs/*.csv`。从候选明细重新分组统计，并与已有汇总及第3页原生表格核对；核对formula集合、候选ID唯一性、阶段参考一致性、收敛状态及候选异常。

- `supplement_slide4.py`：可复现生成脚本；使用现有第3页XML工具，不增加依赖。
- `slide4_relaxation_results.csv`：四等级对比表。
- `slide4_paired_formula_results.csv`：178个formula逐一配对状态及新增标记。
- `slide4_new_match_cases.csv`：三个案例的MP ID、候选ID、匹配数、位移与结构路径。
- `slide4_relaxation_parameters.csv`：逐formula参数依据。
- `slide4_validation.json`：源文件/数据散列、仅第4页发生变化、表格内容及字体校验。

已验证ZIP完整性、所有XML可解析、原生表格与统计一致、文本框边界及估算文字宽度、形状ID唯一、无生成图片。中文微软雅黑，西文Times New Roman。没有Office渲染环境，未进行PowerPoint视觉渲染检查；实际字体显示以打开PPT的环境为准。
