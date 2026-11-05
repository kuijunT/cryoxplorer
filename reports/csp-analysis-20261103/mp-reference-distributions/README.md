# 全部178个MP参考formula的整体结构特征分布

本目录统计完整MP参考数据集，包含成功、失败以及没有可评价弛豫终态的任务，不按匹配结果筛选。原始L1/L3/L5/L8共45/45/44/44个任务，178个不同formula对应178个不同MP ID，每个formula仅计一次。用户指定的连续展示标签L1/L2/L3/L4与原始等级对应关系保存在CSV的`display_level`；原始等级保留在`level`。

- [整体分布图 PNG](figures/reference/ALL_mp_reference_formula_distributions.png) / [PDF](figures/reference/ALL_mp_reference_formula_distributions.pdf)：标题和纵轴明确标为MP reference dataset / reference formulas。本图统计全部178个参考formula。
- [MP—formula对应及特征明细 CSV](mp_reference_formulas.csv)
- [整体频数及百分比 CSV](mp_reference_distributions.csv)
- [范围、中位数、均值与四分位数 CSV](mp_reference_summary.csv)

图中的原子数、不等价位点数、元素种类数、晶系均沿用原始输入CSV字段。原子数`n_atoms`是MP参考输入晶胞原子数，不保证是标准原胞；明细和汇总中另有`primitive_atoms`，来自此前symprec=0.01 Å、角容差5°的标准原胞分析。`n_inequivalent_sites`指对称不等价位点数，并非各等价组的原子重数。

CSV另外保留MP空间群编号和点群操作数（symprec=0.01 Å、角容差5°），不将空间群编号大小视为对称性或复杂度高低。缺失记录见`issues.csv`，本次无特征缺失。百分比分母均为178，不是预测成功率。

样本包含Generation成功35个，以及Relaxation成功75、未匹配102、未知1个；后者也有完整参考结构，因此仍纳入参考数据分布。

核验内容包括formula和MP ID唯一、等级计数、已有匹配状态一致、各指标频数合计178、占比合计100%、来源散列不变。已有成功样本图未改动。

复现：

```bash
MPLCONFIGDIR=/tmp/csp-matplotlib /home/taokuijun/.Structure-search/bin/python reports/csp-analysis-20261103/mp-reference-distributions/analyze_references.py
```
