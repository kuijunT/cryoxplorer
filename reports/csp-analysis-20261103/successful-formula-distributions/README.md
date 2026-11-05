# 各等级成功 formula 的结构特征分布

优先查看 [成功formula逐条明细CSV](successful_formulas.csv)、[等级与阶段汇总CSV](successful_formula_summary.csv) 和 [分布频数及占比CSV](successful_formula_distributions.csv)。均使用UTF-8 BOM，方便Excel打开中文或formula。

统计单位是 **formula × 阶段**。一个formula同一阶段有任意候选命中即计一次，不按命中候选数重复计数。Generation与Relaxation分别统计；Relaxation只评价已收敛终态。匹配结果沿用20261103-104209批次的RMS判据，与当前PPT一致。

| 等级 | Generation成功formula | Relaxation成功formula |
|---|---:|---:|
| L1 | 24 | 42 |
| L3 | 10 | 25 |
| L5 | 1 | 7 |
| L8 | 0 | 1 |

两阶段合计110条成功formula阶段记录，涉及75个不同formula。它们不是110个不同材料。L8的Relaxation未知任务CeCu3Mn4O12不列入成功样本，也不归为真正匹配失败。

## 字段口径

- `n_atoms`：原始等级CSV中MP参考晶胞原子数，是主分布图的横坐标；不是候选结构原子数，也不保证为原胞。
- `n_inequivalent_sites`：CSV的**对称不等价位点**数量；不是每个等价原子组的重数。沿用此前讨论的“不等价位点”口径。
- `n_elements`：CSV的元素种类数。
- `crystal_system`：CSV记录的MP参考晶系。
- `primitive_atoms`：补充保留此前分析标准化的MP原胞原子数（symprec=0.01 Å，角容差5°）。
- `spacegroup`、`symmetry_operations`：补充保留此前重新识别的MP空间群编号与点群操作数（同上容差），空间群编号不是有序的复杂度指标。
- `candidate_count`、`evaluated_count`、`match_count`：对应阶段的候选数、已评价数、命中候选数。仅供追溯，不作为本次formula分布的权重。

例如L8唯一成功formula **K3MnO4**：CSV参考晶胞32原子，标准原胞8原子，不等价位点5、元素种类3、四方晶系。两种原子数不可混用。

频数表的`percentage_of_successful_formulas`分母为该等级、该阶段的成功formula数，**不是该特征条件下的预测成功率**。L8 Generation没有成功样本，图中注明无样本；百分比和范围留空，不填零假装存在分布。非空组中某一类别频数为0则为真实零。特征缺失另见`issues.csv`，本次没有特征缺失。

## 各等级分布图

每张图有四个面板：参考晶胞原子数、不等价位点数、元素种类数、晶系；纵轴为成功formula频数，柱上标注数量。同等级同指标在两阶段使用相同纵轴范围，便于比较。另保存PDF版本。

| 等级 | Generation（PNG） | Relaxation（PNG） |
|---|---|---|
| L1 | [图](figures/generation/L1_successful_formula_distributions.png) | [L1 图](figures/relax/L1_successful_formula_distributions.png) |
| L3 | [图](figures/generation/L3_successful_formula_distributions.png) | [L2 图](figures/relax/L2_successful_formula_distributions.png) |
| L5 | [图](figures/generation/L5_successful_formula_distributions.png) | [L3 图](figures/relax/L3_successful_formula_distributions.png) |
| L8 | [无成功样本](figures/generation/L8_successful_formula_distributions.png) | [L4 图](figures/relax/L4_successful_formula_distributions.png) |

## 复现与核验

代码：[analyze_successes.py](analyze_successes.py)。复用已有结构特征和匹配分组结果，不重新匹配、不修改原始数据或PPT。

```bash
MPLCONFIGDIR=/tmp/csp-matplotlib /home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/successful-formula-distributions/analyze_successes.py
```

已核对：规范化formula唯一、参考路径一致、两个已保存结果表的阶段状态一致、各分布频数合计等于成功formula总数、非空组占比合计100%、来源SHA256不变。记录见[validation.json](validation.json)。

## 2026-11-04：Relaxation 图展示标签调整

仅 `figures/relax/` 中的图标题和文件名改为连续编号：原 L1→L1、原 L3→L2、原 L5→L3、原 L8→L4。源CSV和Generation图仍保留原始等级，匹配数据未改动；连续编号不代表新增了L2或L4实验。对应成功formula数为42、25、7、1。

新旧对应见 [level_mapping.csv](figures/relax/level_mapping.csv)，原图保存在 `archive/relax-original-labels-20261104/`。单独复现此调整运行 `relabel_relax.py`；完整分析脚本也已使用相同的Relaxation展示映射。

## 整体成功分布（2026-11-04）

合并四个等级，采用Relaxation口径：**75个不同的成功formula**，每个formula计一次，不把Generation已成功的35个重复相加。

- [整体分布图 PNG](figures/overall/relax/ALL_successful_formula_distributions.png) / [PDF](figures/overall/relax/ALL_successful_formula_distributions.pdf)
- [整体频数及占比 CSV](overall_relax_distributions.csv)：各原子数、独立位点数、元素数、晶系等的formula频数；各指标频数合计75，占比合计100%。占比是成功样本内部的构成比例，不是该特征条件下的预测成功率。
- [整体范围、中位数及四分位数 CSV](overall_relax_summary.csv)
- [75个成功formula明细 CSV](overall_relax_formulas.csv)

原子数主图继续使用原始CSV的MP参考晶胞原子数；标准原胞另列`primitive_atoms`。仅汇总成功样本的组成，不据此独立判断某特征是否提高预测成功率。分等级图及源CSV不变。

复现：`MPLCONFIGDIR=/tmp/csp-matplotlib /home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/successful-formula-distributions/analyze_overall.py`。
