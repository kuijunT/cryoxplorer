# 交互式结构搜索教程验收 · 2026-11-23

用现有 Core 环境的 Jupyter 内核从 `tests/` 启动 [Notebook](../../tests/structure_search_walkthrough.ipynb)。CPU 示例在独立临时目录使用本地 Symmetrix 和示例 MACE L1 权重，每次请求 2 个候选。保存在仓库中的 Notebook 已清空输出。

| 分支 | 本次验证 |
|---|---|
| PyXtal | 从干净内核运行全部单元格。生成 2 个 NaCl 晶胞，回放的 2 份输入与生成文件的 SHA256 逐份对应，2 个均收敛。排名第一的每原子焓为 −3.381894875 eV。两个候选在生成、弛豫阶段均命中理想 NaCl，共 4 条匹配。 |
| AIRSS | 用 buildcell 和示例 seed 生成 2 个 Si 候选，回放输入指纹一致，2 个均收敛，已选出最低每原子焓结构。默认参考表没有 Si，匹配单元格说明原因后跳过。 |
| TCSP | 使用已有 TCSP 资源和 topn=1，由模板生成 2 个 SrTiO3 候选，回放输入指纹一致，2 个均收敛，已输出排名第一的结构。参考表没有 SrTiO3，跳过匹配。 |
| MatterGen | base 和 chemical_system 配置均用现有资源解析，检查 checkpoint 文件及 CLI 参数。独立 Python 能导入 Torch，CUDA 可用性检查失败，未执行采样、弛豫和分析。 |
| CrystalFlow | CSP 和 DNG 配置均用现有资源解析，检查 checkpoint、配套 scaler 及 CLI 参数。独立 Python 能导入 Torch，CUDA 可用性检查失败，未执行采样、弛豫和分析。 |

默认流程还通过 nbformat 校验、逐代码单元格编译，以及命令输出在 Notebook 中的可见性检查。上述匹配仅演示流程，两个同组成样本不足以估计生成器的成功率。
