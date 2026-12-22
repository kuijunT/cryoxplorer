# CryoXplorer 更新记录

## 尚未发布 · 工作台界面

- 工作台按计算环境显示正在运行和最近创建的实验。侧边栏可直接打开全部实验和参数模板。
- [新建实验](docs/workbench.zh-CN.md#选择结构生成方法)在同一页编辑生成参数、结构弛豫、计算资源和保存位置。离开时可保护未保存的修改，预检通过后单独确认提交。
- [New experiment](docs/workbench.md#choose-a-structure-generation-method) now keeps settings in one form. Review changes before submitting and return to saved experiments from the sidebar.

## 2026-12-21 · 工作台 0.1.12、计算端 0.2.0+workbench.10

- [生成器安装与配置](docs/generator-installation.zh-CN.md)只需选择独立环境和项目目录。按模型核对官方目录、已有配置和旧版 `model/`，支持部分可用和手动覆盖。
- 安装助手可单独补充模型、核验权重、生成清单或修复连接组件。所有命令仍由用户在终端执行。连接组件沿用 `0.1.0+workbench.3`。
- [Set up MatterGen and CrystalFlow](docs/generator-installation.md) using the project folder and Python environment. Verify existing files, add missing weights or create an inventory independently.

## 2026-12-21 · 工作台 0.1.11、计算端 0.2.0+workbench.9

- MatterGen 和 CrystalFlow 分别使用[一套配置](docs/workbench.zh-CN.md#一次配置同一生成器的多个模型)。识别 9 个和 4 个模型，部分安装也可保存。新实验按目标匹配权重，旧配置名继续有效。
- 安装助手默认使用各项目的 `model` 目录。已有文件先检查，临时下载文件会清理。生成器连接组件沿用 `0.1.0+workbench.3`。
- [Share a profile across models](docs/workbench.md#share-one-profile-across-models). Each generator has a model root. Add missing weights and rescan. The agent rechecks the selected model at preflight. Older agents retain per-mode setup.

## 2026-12-21 · 工作台 0.1.10、计算端 0.2.0+workbench.8 和外部适配器 0.1.0+workbench.3

- [结构生成与批量任务](docs/generation-controls.zh-CN.md)支持 9 个 MatterGen 和 4 个 CrystalFlow 官方模型。先选性质，可逐行输入、粘贴或导入 CSV。结果区标明性质尚未实测。
- PyXtal 支持三维晶体的 Hall 设置、计量约定、不对称单元、固定晶格、部分 Wyckoff 占位、分数坐标和元素对最小距离。
- 可选择记录生成轨迹，在文件页下载 EXTXYZ。新参数需要新版计算端。请在两个独立模型环境中使用配套适配器，并保留已有任务依赖的环境。
- [Generation controls and examples](docs/generation-controls.md) cover the 13 checkpoints, paired targets, PyXtal constraints and downloadable trajectories. Use matching Core and adapter wheels for new experiments.

## 2026-12-20 · 工作台 0.1.9 和计算端 0.2.0+workbench.7

- [选择 Slurm 资源](docs/workbench.zh-CN.md#选择-slurm-资源)支持在首次 SSH 连接、公共配置、按任务检查和新建实验时选择分区、账户及显卡。自动读取不会申请资源。按计算环境分别记住 CPU 和 GPU 上次成功的选择，支持刷新和高级手动填写。
- 「检查软件与依赖」「申请并检查计算节点」「准备单样本试算」分别说明检查内容和资源开销。改变任务或资源选择后清除旧的节点检查结果。
- 生成器、弛豫模型和安装助手区分要填写的目录、仅供核对的文件、需要完整文件名的 JSON 清单。示例使用 `~/`。已有设置和实际提交路径保持原样。
- 旧计算端保留手动填写入口。要启用资源列表，请在独立目录安装配套计算端并重连。运行中和排队中的作业继续使用原有环境。生成器适配器仍为 `0.1.0+workbench.2`。

[Slurm resource lists](docs/workbench.md#choose-slurm-resources) now follow the connected cluster. The client remembers successful CPU and GPU choices separately. Setup checklists distinguish the path to enter from files to verify. Update the Linux core in a separate environment to enable automatic discovery.

## 2026-12-20 · 工作台 0.1.8 和计算端 0.2.0+workbench.6（整合试用版）

- 五种生成器的七种模式使用计算端参数名，框内保留中英文说明，宽屏下更多参数每行三项。各模式单独保存星标。
- [AIRSS 结构生成模板](docs/workbench.zh-CN.md#核对科学参数)支持行号、语法高亮、元素对间距范围、空间群列表及更多晶胞约束。计算端升级后可见新增控件。保留原有自动估算及 CLI 输入格式。
- 整合此前单独提供的 0.1.7 预览功能。计算环境按生成器提供安装指引、可复制命令和检查步骤。TCSP、MatterGen、CrystalFlow 的目录、权重和解释器输入框提供填写示例和缺项提示。示例不会作为用户配置提交。
- 提交前按组核对并发数、CPU、GPU 和时限，区分本次预算、计算端核验与运行后的实际用量。
- 完整 AIRSS 控件请配套使用 Linux 计算端 `0.2.0+workbench.6`，外部生成器适配器仍为 `0.1.0+workbench.2`。请保留运行中及排队中作业使用的旧环境。Windows 桌面试用包未签名。

This trial combines the generator installation walkthroughs, field examples and pre-submission resource review from the separate 0.1.7 previews. All seven modes show native parameter names with localized explanations. The [AIRSS template editor](docs/workbench.md#check-the-scientific-parameters) adds line numbers, syntax highlighting, spacing ranges and space group lists. Update the agent to expose new controls.

## 2026-12-20 · 工作台 0.1.7 和计算端 0.2.0+workbench.5

- [实验管理](docs/workbench.zh-CN.md#实验管理和详情)按计算环境列出实验。结构搜索下可切换实验列表和参数模板。打开实验后，概览、分析、结构、资源、日志和文件共用同一个实验，重开后恢复浏览位置。
- 结果按任务和实际组成浏览。新工作台独立任务使用版本 6 清单，服务器按组成保存结构。历史文件不搬迁，ZIP 可选分组或平铺。
- 本机回收站支持单个和批量移入、恢复。永久删除仅限回收站内逐个在线核对的受管实验。请阅读[删除范围和中断处理](docs/workbench.zh-CN.md#回收站与永久删除)。
- API v1 和 Agent 协议 1 保持兼容。新能力由计算端声明。请独立安装新计算端，在途作业继续使用原有环境。

Workbench 0.1.7 remembers where you left each experiment. It groups candidates by task and reduced composition and exports flat or grouped ZIPs. The local recycle bin supports batch recovery. Core 0.2.0+workbench.5 adds grouped output for new independent tasks and verified single-experiment deletion. See the [upgrade and recovery guidance](docs/workbench.md#logs-upgrades-and-rollback).

## 2026-12-20 · Windows 桌面试用版 0.1.6

- 双击 **CryoXplorer.exe** 后，工作台会尝试在后台连接上次使用且已受信任的 SSH 服务器。需要登录时请点顶部的「登录」。首次连接请在独立的 SSH 窗口核对完整指纹。
- 「设置 → 远程连接」可分别关闭启动连接和断线恢复。断线后保留当前页面和草稿，最多尝试恢复三次。恢复时只同步状态，不重发实验或试算。
- 保留 `CryoXplorer-SSH.cmd` 作为终端认证入口。此次 SSH 改动沿用 API v1 和 Agent 协议 1，无需升级 Linux 端。试用包待 Windows 实机验证。

Windows desktop 0.1.6 adds silent SSH startup, native OpenSSH prompts and bounded reconnects. Recovery never replays a submission. The terminal launcher remains available. These connection changes require no Linux agent upgrade.

## 未发布 · 自动计算资源分配

- AIRSS + Symmetrix 搜索与候选重放可在工作台或 CLI 选择[自动优化](docs/automatic-computing.zh-CN.md)。手动配置保持默认。试算由用户单独启动，使用真实初始结构，与正式结果隔离。
- 支持私有模型转换缓存、节点内编译协调、单体系 CPU 多进程、分片续跑和动态批量。修复短时 Slurm 分配下候选重放可能空跑的问题。Slurm 多卡默认关闭。
- 自动实验使用新的运行记录格式。请配套更新计算端和客户端，保留旧环境供在途作业继续运行。已分发的试用包不因本次源码修改而更新。

The source build adds [optional resource planning](docs/automatic-computing.md), isolated per-system calibration, verified cache reuse, CPU workers, adaptive batches and recovery for AIRSS + Symmetrix. Manual settings remain the default. Use matching client and compute builds for automatic runs. Slurm multi-GPU execution remains experimental.

## 2026-12-18 · 工作台 0.1.5 · Linux 计算端 0.2.0+workbench.4

- 新建实验分为计算环境、结构生成、弛豫与资源、确认提交四步。结构生成页按算法组织七种方法。星标偏好保存在本机，模板可单独复制生成参数或创建完整副本。
- 随机搜索支持空间群编号、晶系和元素对间距。按对称位点生成可修改构造系数和空间群识别容差。原型替换可控制氧化态筛选和目标空间群。扩散和流模型分别开放校正和退火参数。
- 计算端按生成模式声明字段。新模型环境配套使用外部适配器 `0.1.0+workbench.2`。请分别部署到新目录，保留正在运行实验使用的版本、配置与资源。API v1 和 Agent 协议 1 保持兼容。

Workbench 0.1.5 groups seven methods by algorithm in a four-step flow. Star frequent settings, compare generation templates or open complete copies. Core `0.2.0+workbench.4` exposes mode-specific controls for construction, symmetry checks, prototype filtering, diffusion correction and flow annealing. Install matching external adapters `0.1.0+workbench.2` in separate model environments. Preserve previous installations for pending and active jobs.

### 计算环境与生成器表单

- 计算环境新增分类总览和按任务检查。可登记已有环境、数据与模型，独立执行深入检查。单样本试算和计算节点检查均需另行确认。
- 首次连接、SSH 向导和计算环境提供安装助手。可生成联网或离线安装步骤，执行后复检。
- 新建实验支持按方法填写参数和任务列表，可保存草稿并在补齐资源后返回。参见[工作台指南](docs/workbench.zh-CN.md)。

The workbench now checks dependencies by category or task, registers scientific resources and prepares installation commands before connecting to Core. Each method has its own form. Drafts can be resumed after setup. Compute-node checks and sample trials require separate confirmation. See the [workbench guide](docs/workbench.md).

## 2026-12-17 · 工作台 0.1.4 · Linux 计算端 0.2.0+workbench.3

- Windows 桌面版双击后先显示启动提示。窗口和本机服务并行初始化，便携包预编译 Python 模块。主窗口出现后提示自动关闭。
- 新建实验可选择或新建项目目录。留空使用默认工作区，新实验统一放入“实验名-短编号”文件夹。通过计算环境授权个人存储目录，Slurm 可单独检查共享目录。
- 实验概览新增数据与文件，支持复制完整路径、分页浏览、文本和三维预览以及分块下载。旧实验保留原位置。保留默认工作区的位置索引和实验目录，续跑时使用原路径。
- 客户端与计算端分别解压或安装到新目录，保留已有运行使用的环境。API v1 和 Agent 协议 1 保持兼容，旧计算端可继续执行原有操作。Windows 试用包未签名。

The Windows desktop client shows a splash screen, starts its window and local service in parallel and supports precompiled Python modules. Workbench 0.1.4 and Linux core `0.2.0+workbench.3` add named experiment folders, authorized storage locations, Slurm shared-directory checks and read-only file browsing, previews and downloads. Keep both the default workspace index and the experiment folders. Existing runs stay in place. Install side by side and keep the newer agent for new folders if rolling back.

## 2026-12-17 · 工作台 0.1.3 · Linux 计算端 0.2.0+workbench.2

- 首次使用可直接选择 SSH 或本机 Linux，演示工作区单独提供模拟实验和资源曲线。保留旧用户的环境、模板和缓存。
- 新增 SSH 别名选择、端口、远端环境发现、节点资源面板和每个连接的 Slurm 默认值。认证继续交给系统 OpenSSH。
- 在实验管理中按实验或体系查看 CPU、RSS、进程级 GPU 和显存曲线。在计算端持续记录，用量报告包含并行用时、续跑、Slurm 分配和 CSV 导出。驱动不支持的指标保持缺失。
- 保留 API v1 和 Agent 协议 1。旧 Agent 可继续处理原有操作。监控新实验时，请在独立环境安装新版计算端，既有任务仍使用原环境。先退出旧客户端，再将新版解压至新目录。需要回滚时切回原目录和原计算环境。Windows 桌面试用版未签名。

Version 0.1.3 adds first-run setup, SSH discovery, node inspection, saved Slurm defaults and per-experiment resource charts and reports. New recordings require Linux core `0.2.0+workbench.2`. API v1 and agent protocol 1 remain compatible. Keep the previous installation and computing environment for rollback and for jobs already submitted.

## 2026-12-17 · 客户端与工作台 0.1.2

- 重做工作台、实验表单、分析页和结构查看等页面的布局。浅色和深色共用一套数据图表，主题偏好保存在本机。
- 支持用 `Ctrl + K` 按名称、化学式、编号或方法查找实验。小窗口可以展开或收起侧栏，宽表单独滚动。
- 更新晶体预览、元素图例和窗口图标。聚焦三维视图后，方向键旋转，加减键缩放，`0` 重置。
- Windows 桌面包和浏览器包、Linux 浏览器包同步更新。先退出旧程序，再解压到新目录。沿用原来的模板和缓存，计算端和 Agent 协议不变。Windows 试用包未签名，仍需实机复核。

Version 0.1.2 refreshes the workspace, plots and 3D controls. Use the sun or moon to switch themes and Ctrl + K to find an experiment. Extract to a new folder after exiting the previous client. Existing data and the Agent protocol remain compatible.

## 2026-12-16 · 客户端 0.1.1

- Windows x64 新增桌面便携包。完整解压后双击 `CryoXplorer.exe`，保留同一目录的 `_runtime`。桌面窗口使用系统 WebView2，支持文件导出和 SSH 终端。
- 浏览器包继续保留。两个入口使用相同的本机 API v1、Agent 协议 1 和用户数据目录。切换版本前先退出已启动的客户端。Core 和已有科研运行无需更新。
- 桌面包未签名，需在 Windows 实机验证。首次试用方法见包内 `README.txt`。

The 0.1.1 Windows x64 desktop archive opens in a dedicated WebView2 window. Extract the whole folder, keep `_runtime` next to the EXE, and use the included terminal or browser launcher if needed. The existing Agent protocol and personal data directory are unchanged. Native Windows validation is pending.

## 2026-12-16 · 工作台试用版

| 模块 | 版本 | 兼容范围 |
|---|---|---|
| Linux Core 与 Agent | 0.2.0+workbench.1 | 原有 CLI，schema 3 和 4，Agent 协议 1 |
| 可选外部生成器适配器 | 0.1.0+workbench.1 | MatterGen、CrystalFlow 各自的独立 Python 环境 |
| 工作台客户端 | 0.1.0 | 本机 API v1，Agent 协议 1 |
| 前端 | 0.1.0 | 与客户端静态资源一起升级 |

- 新增中英文浏览器工作台、独立演示环境、AIRSS 表单、实验模板、只读历史登记和本地数值索引。
- 新增 `cryox agent` 和本机或 SSH 通道。支持独立计算进程、受限 Slurm 提交、按运行身份停止、恢复及重试保护。
- 登录节点与计算节点可分别检查 `libcudart.so` 加载情况，Symmetrix GPU 配置会显示相应提示。
- 增加按组成筛选、焓分布、候选对比、三维结构、轨迹帧、参考匹配、多阶段弛豫和经校验的 ZIP 导出。
- 通过计算端配置登记其他生成器、模型和参考文件。命令行原有入口与计算包基础依赖保持不变。
- 计算端 wheel 增加外部适配器的校验文件。预检会识别适配器缺失或源码不一致，避免在 GPU 作业启动后才发现。离线分发包含单独的适配器 wheel。
- 增加隔离的会话、操作历史、诊断预览、离线包构建脚本和回归检查。
- 候选保留原始失败原因。部分 AP 的 torch_sim 分支缺少明确收敛标记。仓库内提供针对已核验版本的可选独立副本工具，默认不启用，旧记录保持原样。

### 升级提示

原始 0.2.0 不含 Agent。请为试用版新建计算环境，核对 `cryox agent --check`，保留正在执行任务的旧环境。客户端升级前备份用户数据目录，回滚时切回旧版程序、环境和备份。浏览器发行包不含外部科学工具、模型或桌面 WebView 运行时。Windows 便携包仍需在 Windows 实机复核。

### Trial release notes

The original 0.2.0 distribution lacks the agent. Use a separate Core environment and verify `cryox agent --check`. Keep prior environments for queued and running jobs. Back up user data, install the new client side by side and restore the previous client and backup if necessary. The offline browser bundles exclude external scientific tools, weights and native desktop runtimes. The Windows portable package still needs a native Windows run.
