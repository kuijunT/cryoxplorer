# MATCSG 用户教程

[English](README.md) · **简体中文** · [项目首页](../README.zh-CN.md)

**MATCSG 1.0.0** · [安装计算端](installation.zh-CN.md#安装-linux-计算端) · [命令行生成并匹配 NaCl](cli-parameters.zh-CN.md#example) · [离线双语参数手册](cli-parameters.html)

首次体验可直接使用演示环境。需要在本机完成一次真实计算时，先试用 PyXtal 的 CPU 示例。两条路径都无需 GPU 或弛豫权重。

## 先体验工作台

[打开发行包](workbench.zh-CN.md#第一次打开)或[从源码启动](installation.zh-CN.md#从源码启动工作台)。选择**体验演示环境**，跟着教程[试一次搜索](workbench.zh-CN.md#先用一分钟体验操作)。演示使用模拟数据，无需 SSH 账号、模型或计算配额，即可对比结构、查看资源曲线。

[图形工作台教程](workbench.zh-CN.md) · [Windows 桌面版](../desktop/README.md) · [浅色预览](images/workbench-zh.png) · [深色预览](images/workbench-dark-zh.png) · [资源监控](images/workbench-resources-zh.png)

| 想完成的操作 | 从这里开始 |
| --- | --- |
| 准备真实计算 | [安装 Linux 计算端](workbench.zh-CN.md#准备真实-linux-计算环境)，核对[各方法的依赖](installation.zh-CN.md)，[登记工作区、模型与生成器配置](workbench.zh-CN.md#指定工作区和模型)。 |
| 安装 MatterGen 或 CrystalFlow | [接入已有环境、首次安装或补充模型](generator-installation.zh-CN.md)。 |
| 按性质或位点生成 | [输入性质、晶格和位点，配置采样参数](generation-controls.zh-CN.md)，查看[真实结构与验证记录](validation/generator.zh-CN.md)。 |
| 选择弛豫压力 | [了解零压与固定晶胞的关系](workbench.zh-CN.md#外部压力与晶胞弛豫)，[核对 AIRSSpy 和模型环境版本](installation.zh-CN.md#airsspy-与零压弛豫)。 |
| 选择计算环境 | [连接本机 Linux、SSH 服务器或 Slurm 集群](workbench.zh-CN.md#连接机器)，分别核对登录节点和计算节点。 |
| 创建和管理实验 | [输入化学式、设置批量参数、提交、停止与续跑](workbench.zh-CN.md#提交观察和恢复)，也可以只读登记已有的命令行计算结果。 |
| 查看资源用量 | [读懂 CPU、内存、GPU 和显存曲线并导出报告](workbench.zh-CN.md#读懂资源用量)。 |
| 分析结果 | [筛选低焓结构、对比三维结构、导出候选](workbench.zh-CN.md#低焓筛选与导出)。 |
| 排查问题或换版本 | [查看日志、备份用户数据、升级与回滚](workbench.zh-CN.md#日志与升级)。 |

## 命令行四课

先[安装 Linux 命令行工具](installation.zh-CN.md#安装-linux-计算端)，再查阅[命令行指南](usage.zh-CN.md)或[参数参考](cli-parameters.zh-CN.md)。只想分析已有结果时，可直接从第四课的离线实例开始，无需生成器或模型。

1. [准备输入与独立工作目录](../examples/01-prepare-inputs/README.zh-CN.md)
2. [用五种生成器生成结构](../examples/02-generate/README.zh-CN.md)
3. [直接弛豫或重放已有候选](../examples/03-relax/README.zh-CN.md)
4. [离线匹配分析与收敛结构排名](../examples/04-analyze/README.zh-CN.md)

[交互式 Notebook](../tests/structure_search_walkthrough.ipynb) · [科研引用清单](references.md)

## 开发与维护

[模型环境与复现条件](maintenance/model-environments.md) · [Slurm 专项验收](validation/workbench-slurm.zh-CN.md)

[架构与测试](maintenance/workbench.zh-CN.md) · [离线打包](maintenance/workbench.zh-CN.md#构建离线包) · [历史验证记录](validation/workbench.zh-CN.md) · [更新记录](../CHANGELOG.md)

[设计与接口](design/README.md) · [历史架构与故障排查记录](../CHANGELOG.md)
