# 第五部分：结构特征与统计分析

最终演示文稿：[随机结构搜索结构总结_完整统计分析.pptx](../随机结构搜索结构总结_完整统计分析.pptx)。第5–8页为本次分析，前4页保持不变。

从[分析报告](report.md)开始阅读，包含统计口径、主要发现、图表、限制及复现命令。

- `analyze.py`：复用项目参考特征函数和候选几何缓存，重新关联当前匹配标签，统计并绘图。
- `verify_sources.py`：核对178组提交记录和223008个结构文件的散列。
- `write_report.py`：从保存的统计表组织报告。
- `build_slides.py`：在分析和图表完成后，替换第5页并追加第6–8页。
- `figures/`：四幅图的PNG及PDF，可独立使用。
- `formula_features.csv`：178个formula的参考特征、当前阶段结果及候选数量。
- `candidate_features.csv.gz`：223008条候选阶段记录；旧分析的匹配标签不被导入。
- 其他CSV：等级汇总、原子数/晶系/空间群分组率、关联及案例组统计。
- `issues.csv`：特征异常清单，本次为空；L8一个匹配未知任务保留在formula表中。
- `analysis_manifest.json`、`source_verification.json`、`ppt_validation.json`：来源、散列、方法及交付校验。

未知formula未归入失败；特征条件成功率按已知任务计算，整体PPT第3/4页仍按全部任务计算。详情见报告。
