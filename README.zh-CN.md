# MATCSG

[English](README.md) · **简体中文**

MATCSG 是一款面向材料科研人员的高通量晶体结构搜索、弛豫、筛选与可视化分析软件，支持本机计算、远程服务器和 Slurm 集群。

**MATCSG 1.0.0**　Windows x64 桌面包内含浏览器启动器和 Linux 计算端。

本次交付的 `MATCSG-1.0.0-windows-desktop-x86_64.zip` 支持[每个生成器只配置一次](docs/workbench.zh-CN.md#一次配置同一生成器的多个模型)。连接配套计算端后，选择 Python 环境和项目目录即可[自动识别模型与清单](docs/generator-installation.zh-CN.md)。

[快速体验](#快速体验) · [安装指南](docs/installation.zh-CN.md) · [用户教程](docs/README.zh-CN.md) · [命令行](#命令行) · [更新记录](CHANGELOG.md)

**首次升级**　计算端使用 `matcsg`，工作台单独使用 `matcsg-client`。请先阅读[配置迁移与历史实验](docs/workbench.zh-CN.md#migration)，保留在途作业的原环境。

![演示工作台中的近期实验、CaTiO3 扩胞结构、焓分布与候选状态](docs/images/workbench-zh.png)

## 快速体验

向维护者获取发行包与 `SHA256SUMS`，也可以[从源码启动浏览器版](docs/installation.zh-CN.md#从源码启动工作台)。拿到安装包后，请先[核对校验值](docs/workbench.zh-CN.md#第一次打开)，再完整解压。

| 使用环境 | 安装包文件名结尾（含其他构建方式） | 启动方式 |
| --- | --- | --- |
| Windows x64 桌面版（推荐） | `windows-desktop-x86_64.zip` | 双击 `MATCSG.exe`，保留旁边的 `_runtime` 文件夹 |
| Windows x64 浏览器版 | `windows-x86_64.zip` | 双击 `MATCSG.cmd`，保持终端打开 |
| Linux x86-64 浏览器版 | `linux-x86_64.tar.gz` | 在解压目录运行 `./MATCSG` |

[Windows 桌面版](desktop/README.md)需要 WebView2 和 .NET Framework。Windows 发行包尚未签名，原生窗口仍待实机验证。

1. 首次启动，点击**体验演示环境**。演示使用模拟数据，无需连接服务器、准备模型或申请计算资源。
2. 在**全部实验**点实验名，打开**结果分析**，选中一个体系，把 **Top N** 设为 3。选中一条候选，点击**查看**，并排对比初始结构和弛豫后的三维结构。
3. 在同一实验打开**资源监控**查看模拟用量曲线，或跟着教程[创建一次批量搜索](docs/workbench.zh-CN.md#先用一分钟体验操作)。

[实验详情](docs/workbench.zh-CN.md#实验管理和详情)会记住上次打开的页签和候选。可以在[回收站](docs/workbench.zh-CN.md#回收站与永久删除)批量恢复实验。新建独立任务的[分组目录](docs/workbench.zh-CN.md#新旧目录和-zip-对照)按实际组成整理结果。

## 从化学式到候选结构

| 步骤 | 可以完成的工作 |
| --- | --- |
| 生成结构 | 选择方法，填写体系或任务条件，核对生成参数，也可使用参数模板 |
| 弛豫 | 选择模型、优化器、力收敛阈值和压力，复用候选开展下一阶段弛豫 |
| 管理批量实验 | 按体系跟踪进度、查日志、停止和续跑，也可只读登记已有的命令行计算结果 |
| 监控资源 | 分开查看连接节点的整体负载和实验的 CPU、内存、GPU、显存用量，导出包含用时和消耗统计的 CSV |
| 筛选低焓结构 | 在同一实验、同一任务和相同组成内，对通过校验的收敛候选按 Top N 或焓差 ΔH（meV/atom）筛选 |
| 对比与导出 | 并排旋转查看初始和弛豫结构，检查轨迹、匹配参考结构，导出 CSV、CELL、RES、CIF 及来源信息 |

![单个演示实验的 CPU、内存、GPU 和显存用量曲线](docs/images/workbench-resources-zh.png)

[资源报告](docs/workbench.zh-CN.md#读懂资源用量)只跟踪能确认归属的任务进程。GPU 利用率取采样期间最忙进程的读数，缺失值显示为 `—`。实验完成（`DONE`）时，请单独核对达到收敛条件（`CONVERGED`）的候选数量。

当前源码版的 AIRSS + Symmetrix 搜索可以[自动分配计算资源](docs/automatic-computing.zh-CN.md)。指定设备与资源上限后，可选择每个体系用一个真实结构试算，也可直接跳过。默认仍为手动配置。

## 支持的计算方法

| 方法 | 用途 |
| --- | --- |
| AIRSS | 调用 `buildcell` 和具备相应接口的 AIRSSpy `ap` 执行随机搜索 |
| [TCSP](docs/references.md#tcsp-20-template-based-crystal-structure-prediction) | 基于南卡罗来纳大学的研究，通过模板替换和本地 BERTOS 推理生成有序候选库 |
| PyXtal | CPU 三维晶体生成，指定 Hall 设置、Wyckoff 位点、晶格和元素对最小距离 |
| MatterGen | 9 个模型，支持带隙、磁性、体积模量、空间群、元素及联合目标 |
| CrystalFlow | 4 个模型，支持固定晶胞组成、指定压力、无条件和指定形成能生成 |
| 弛豫 | Symmetrix、ASE/MACE、torch_sim，需提供兼容的本地模型 |

在**新建实验**的**生成方法**菜单中，可从[九种结构生成方法](docs/workbench.zh-CN.md#选择结构生成方法)中选择，固定常用参数或预览模板差异。[Slurm 资源自动识别](docs/workbench.zh-CN.md#选择-slurm-资源)可列出可用分区。请按需[配置生成器和弛豫模型](docs/workbench.zh-CN.md#指定工作区和模型)。MatterGen 与 CrystalFlow 各自使用[独立 GPU 环境](docs/installation.zh-CN.md#外部模型环境)。科学计算工具、数据集和模型权重需另行准备。

参见[完整参数与批量示例](docs/generation-controls.zh-CN.md)和[真实结构生成记录](docs/validation/generator.zh-CN.md)。性质引导值需另行计算验证。

## 运行真实实验

先[准备 Linux 计算端](docs/workbench.zh-CN.md#准备真实-linux-计算环境)，在计算机器上运行 `matcsg agent --check`。[自选实验目录、预览与下载文件](docs/workbench.zh-CN.md#在哪里找实验和文件)请参阅工作台指南。客户端与 Agent 使用协议 1。

- **远程 Linux 或 Slurm**　选择**连接远程服务器**，选择 SSH 别名或填写地址、用户名和端口。Windows 桌面版在 SSH 弹窗核对主机指纹，浏览器版在系统终端核对。[选择环境](docs/workbench.zh-CN.md#连接机器)和执行方式。提交 GPU 作业前检查计算节点。
- **本机 Linux**　确认启动工作台的终端能找到 `matcsg`，选择**使用本机计算**。
- **首次运行**　建议[先用 Si 尝试一次](docs/workbench.zh-CN.md#提交观察和恢复)，确认生成正常后，再启用弛豫或扩大批量。

## 命令行

批处理脚本可直接使用 [Linux 命令行工具](docs/installation.zh-CN.md#安装-linux-计算端)。命令行与工作台共用计算核心和运行记录。

### 从源码安装计算端

在 Linux 上激活准备使用的 Python 3.12+ 环境，进入包含根目录 `pyproject.toml` 的源码目录。

```bash
python -m pip install -e .
matcsg --version
matcsg run --help
```

没有 AIRSS 或弛豫模型时，可用 `python -m pip install -e '.[pyxtal]'` 安装可选依赖，在 CPU 上[生成并匹配一个 NaCl 结构](docs/cli-parameters.zh-CN.md#example)。[图形工作台](docs/installation.zh-CN.md#从源码启动工作台)单独安装。

### 尝试生成一个 Si 候选

先[准备 AIRSS](docs/installation.zh-CN.md#安装-linux-计算端)，再从仓库根目录运行以下命令。此处只生成结构，无需弛豫模型。

```bash
work=$(mktemp -d)
matcsg run --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell \
  --generate-only --num-structures 1 \
  --output-dir "$work/outputs/si-generation" \
  --run-dir "$work/runs/si-generation"
matcsg status "$work/runs/si-generation" --json
```

一次尝试也可能失败。先核对状态，成功后可在 `$work/outputs/si-generation/Si/generation/` 找到 CELL 文件。详见[命令与计数规则](docs/usage.zh-CN.md)、[四课实例](docs/README.zh-CN.md#命令行四课)和[任务配置](docs/design/task-contract.md)。

## 软件架构

```text
Windows 桌面窗口 / 本机浏览器
    ↕ 本机 API v1
Python 客户端 · 设置、模板和 SQLite 索引
    ↕ 本机子进程或 SSH
Linux Agent → MATCSG 计算核心 → 直接执行或 Slurm
    ├── runs/       配置、记录和进度
    └── outputs/    生成与弛豫结构
```

原始结果保存在计算机器上。客户端索引候选数值，按需读取结构文件。

[全部教程](docs/README.zh-CN.md) · [升级与回滚](docs/workbench.zh-CN.md#日志与升级) · [试用验证记录](docs/validation/workbench.zh-CN.md) · [开发与维护](docs/maintenance/workbench.zh-CN.md) · [设计与接口](docs/design/README.md)

发表论文时请按实际使用情况引用[方法、软件和数据](docs/references.md)，并参阅 [TCSP 第三方声明](src/matcsg/generation/tcsp/LICENSE-TCSP.txt)。
