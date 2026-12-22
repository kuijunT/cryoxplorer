# 安装和配置 MatterGen 或 CrystalFlow

[English](generator-installation.md) · [返回工作台指南](workbench.zh-CN.md)

使用同一发行版的工作台、Linux 计算端和生成器适配器。已有模型权重可以保留在原处。

**工作台和 CLI 的路径填到哪一级？** 以 MatterGen 带隙模型为例，工作台填写独立 Python 环境目录和项目目录 `~/packages/mattergen`。识别后确认 `dft_band_gap` 可用。直接运行 CLI 时，在模型 YAML 中填写解释器 `runtime.python`（含 `bin/python`）、源码目录 `source_root`、清单文件 `environment_file` 和具体的 `model_dir`（如 `~/packages/mattergen/checkpoints/dft_band_gap`）。[带隙任务示例](generation-controls.zh-CN.md)使用同一组权重。

先连接准备运行实验的服务器，打开「计算环境 → 结构搜索 → 分类总览」，展开生成器。

| 手上已有的内容 | 从哪里开始 |
|---|---|
| 已有配置，只想做实验 | 在新建实验中选择研究目标和「模型配置」 |
| 软件和模型已安装，第一次接入 | 点「配置结构生成器」，[填两个目录](#填两个目录) |
| 已安装软件，只缺部分权重 | 点「查看安装步骤 → 补充已有模型」，或从缺失项进入[补充模型](#补充模型) |
| 从未安装过生成器 | 点「查看安装步骤 → 全新安装」，跟着[首次安装](#首次安装)操作 |

## 填两个目录

`~/` 代表计算端登录账号的主目录。请按自己的安装位置填写。灰色示例只帮助判断要填到哪一层。

| 输入框 | MatterGen 示例 | CrystalFlow 示例 | 怎样核对 |
|---|---|---|---|
| Python 环境目录 | `~/matcsg-envs/mattergen` | `~/matcsg-envs/crystalflow` | 打开所填目录能找到 `bin/python`，输入框里省略 `/bin/python` |
| 项目目录 | `~/packages/mattergen` | `~/packages/crystalflow` | 第一层有隐藏的 `.git` 和 `mattergen/` 或 `diffcsp/`，请填整个项目文件夹 |

1. 确认配置名称，可以改成便于记忆的新名称。只匹配到一个环境时，核对自动选中的路径。若有多个，从下拉框选安装了对应生成器的独立环境。
2. 填写项目目录，点「检查安装情况」。首次校验大文件可能需要等待。检查不会加载模型、下载文件或申请计算节点。
3. 核对 Python 环境、项目源码、生成器连接组件和环境依赖清单。四项通过且至少一个模型可用时，点「保存配置」。看到 `7 / 9` 表示可以使用其中七个。若提示已有相同配置，直接复用即可。
4. 新建实验时选择研究目标。例如限定元素集合匹配 `chemical_system`。无条件扩散默认使用 `mattergen_base`，也可改选 `mp_20_base`。预检会再次核验所选文件。

![MatterGen 两个目录与部分可用的示例](images/workbench-project-partial-zh.png)

### 什么时候需要高级配置

展开[高级配置](images/workbench-project-advanced-zh.png)可以查看各模型实际采用的文件夹。工作台逐个模型检查手动指定的根目录、已有配置、项目官方目录、旧版 `model/`，采用第一个校验完整的模型文件夹。不同模型可以分散在这些位置，同一模型的文件必须来自同一文件夹。识别过程中不会移动文件。

- **模型根目录**填包含多个模型文件夹的上一级。例如 `~/packages/mattergen/checkpoints`。已有旧版 `model/` 通常无需填写。
- **环境依赖清单**填 JSON 文件的完整路径。程序优先使用手动路径，然后查找相同生成器和 Python 环境已保存的有效清单，再检查该环境中的 `inventory.json`。已有清单可以用其他文件名。
- **恢复自动识别**清除本次手动指定的两个高级路径并重新检查。已保存的配置和磁盘文件保持原样。

## 首次安装

在 Windows 解压客户端，打开 `Linux-Core`。把 `matcsg_generators-1.0.0-py3-none-any.whl` 和 `SHA256SUMS` 上传到服务器的 `~/matcsg` 文件夹。还没配置主环境时，先按[工作台使用指南](workbench.zh-CN.md#准备真实-linux-计算环境)连接计算端。保留运行中任务的环境。

1. 打开 Linux 终端。远程服务器可从 Windows PowerShell 用 `ssh 用户名@服务器地址` 登录，将两项换成管理员提供的信息。后续所有命令都在允许安装软件的 Linux 主机上用 Bash 执行。
2. 在[安装助手](images/workbench-project-install-zh.png)选「全新安装」，核对项目目录、独立环境目录和连接组件安装包。新建请选尚不存在的目录。勾选「在已有环境中安装」会向该环境写入依赖，只选择专用、空闲的环境。
3. 选择模型范围和下载方式，点「生成分步安装指南」。首次检查会列出工具和安装包摘要，与可信的 `SHA256SUMS` 中相应文件那一行对照。
4. 每次点「复制本步命令」，切回终端粘贴整段，按回车。看到本步对应的 `[OK]` 和编号后再在助手中确认。没有成功标记就停在当前步，按提示处理后重试。助手本身只提供命令。

| 阶段 | 怎样判断完成 | 如果没有完成 |
|---|---|---|
| 下载项目 | Git 版本与助手固定的提交一致 | 普通源码 ZIP 缺少 `.git`。用助手的克隆命令下载到新目录，保留旧项目 |
| 创建独立环境 | MatterGen 新环境显示 Python 3.10，CrystalFlow 显示 3.11 | 已有目录先核对用途。需要新建时换未使用的路径 |
| 安装软件和依赖 | 所有依赖步骤均有成功标记 | 核对网络或离线包。CrystalFlow 的单独依赖步骤也需要执行 |
| 安装连接组件 | 所选环境可以找到对应组件 | 检查上传的文件名含 `generators`，核对组件版本 |
| 下载或检查权重 | 显示校验通过，已有完整模型自动跳过 | 按下节检查来源，保留损坏文件并选择空目录补装 |
| 生成清单 | 依赖检查通过，环境目录内生成 `inventory.json` | 已有文件不会被覆盖。先确认能否从高级配置中直接选择 |
| 回到配置 | 点「带入路径并配置」，看到四项检查结果和模型数量 | 逐项处理后保存。需要正式试算时另外确认提交 |

**离线安装。** 准备同版本 Git 仓库，连隐藏的 `.git` 一起复制。请站点维护者提供适配 Linux、Python 和 CUDA 的全部依赖及构建用 wheel、校验清单和所需 Python。选择「离线安装」，指定上传后的安装包目录。MatterGen 请提前放好所选模型的完整文件。CrystalFlow 可将官方 `ckpt-v1.0.0.zip` 放到项目目录，或提前解压。仅检查模式只读取解压好的文件。

## 补充模型

1. 在不可用的模型旁点「获取模型」「补齐权重」或「查看目录要求」。助手会保留配置并选中对应模型。也可在「补充已有模型」中填写项目路径，点「检查已有模型」。
2. 选择全部或指定模型。只想核对时选「已有模型，仅检查完整性」。可从官方资源按钮打开网页或复制链接，在能联网的电脑上准备文件。
3. 按向导逐步运行命令。补充模型无需重装 Python 或生成器。完成后返回配置并重新检查。已有配置可直接重新识别模型。

| 生成器 | 下载位置与校验要求 |
|---|---|
| [MatterGen 源码](https://github.com/microsoft/mattergen) | [官方获取说明](https://github.com/microsoft/mattergen#get-started-with-a-pre-trained-model)和 [Hugging Face 模型文件](https://huggingface.co/microsoft/mattergen/tree/main/checkpoints)。默认全部 9 个约 4.3 GiB，可只选部分。克隆后可能只有 Git LFS 占位文件。优先用 Git LFS，无法使用时可切换到「官方文件直连」。每个模型要有配套的 `config.yaml` 和完整的 `checkpoints/last.ckpt` |
| [CrystalFlow 源码](https://github.com/ixsluo/CrystalFlow) | 源码和模型分开提供。[官方发布页](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1)提供[四个模型的 ZIP](https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip)。缺文件时命令先校验完整压缩包，再提取所需文件。每个模型需要一个 `.ckpt`、`hparams.yaml`、`lattice_scaler.pt`、`prop_scalers.pt` 和 `prop_scaler.pt` |

以下是目录示例，输入项目目录时停在每棵树的第一行。

```text
~/packages/mattergen/
├── mattergen/common/utils/globals.py
└── checkpoints/
    ├── mattergen_base/
    └── chemical_system/
        ├── config.yaml
        └── checkpoints/last.ckpt

~/packages/crystalflow/
├── diffcsp/
└── ckpt-v1.0.0/
    ├── CSP-mp-20/
    ├── DNG-mp-20/
    ├── CSP-mp-calypso-60/
    └── DNG-mp-20-Ef/
```

## 常见提示

| [检查结果](images/workbench-project-repairs-zh.png) | 可以怎么做 |
|---|---|
| 仅有 Git LFS 占位文件 | 点「补齐权重」。若 Git LFS 连接失败，改选官方文件直连并重新生成命令 |
| 缺少配套文件 | 在「查看目录要求」核对具体文件名。权重和配套文件必须属于同一个模型 |
| 校验失败或出现多份权重 | 保留原件，选择新的空目录获取完整模型。回到高级配置，指定该模型根目录并检查 |
| 源码版本不匹配 | 点「查看兼容版本」，在新目录获取 [MatterGen 固定版本](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16)或 [CrystalFlow 固定版本](https://github.com/ixsluo/CrystalFlow/tree/9c25ff0245d787efd87c9d1d797a8968443608cc) |
| 缺少连接组件 | 在对应的独立环境里执行组件步骤，随后回到表单检查 |
| 缺少依赖清单 | 点[生成环境清单](images/workbench-project-inventory-zh.png)，在终端执行专用命令，确认 `inventory.json` 出现。若之前指定了无效路径，请改选新文件或恢复自动识别 |
| 仍要填写四个路径 | 当前连接沿用旧版 Core，可以继续用旧表单。需要自动识别时，连接新版计算端并刷新环境 |

检查通过表示文件和所选配置已经匹配。可在「按任务检查」继续检查软件与依赖。「申请并检查计算节点」会另行申请资源，「准备单样本试算」只打开草稿，确认提交后才开始计算。
