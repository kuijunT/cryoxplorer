# 安装与环境检查

[English](installation.md) · **简体中文** · [教程首页](README.zh-CN.md)

| 使用目标 | 在哪里安装 |
| --- | --- |
| 体验演示或管理远程任务 | 向维护者获取适合个人电脑的工作台 0.1.5 试用包和 `SHA256SUMS`，[核对、解压并启动](workbench.zh-CN.md#第一次打开)。压缩包已包含客户端运行环境和网页资源。 |
| 从源码运行浏览器版 | 在个人电脑上[构建前端并安装 Python 客户端](#从源码启动工作台)。 |
| 用图形界面或命令行进行真实计算 | 在 Linux 计算机器上[安装计算端 wheel 或准备离线环境](workbench.zh-CN.md#准备真实-linux-计算环境)，也可[从源码安装计算端](#安装-linux-计算端)。按所选方法另备工具、数据和权重。 |

本机 Linux 计算需要同时安装客户端和计算端。远程连接需要系统 OpenSSH 客户端。演示使用模拟数据，只需客户端。

## 从源码启动工作台

使用有权限访问的[私有仓库](https://github.com/kuijunT/cryoxplorer)或维护者提供的源码包。以下示例在 Linux 的 Bash 终端运行，需 Python 3.12 及以上版本、Node.js 24 及以上版本和 npm。首次安装需能访问软件源或已准备好的镜像。从项目根目录开始，单独建立客户端环境。

```bash
python3.12 -m venv "$HOME/.venvs/cryox-client"
source "$HOME/.venvs/cryox-client/bin/activate"
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
python -m pip install -e ./client
cryox-client
```

构建会把页面写入 `client/src/cryox_client/static/`。修改前端后重新构建。启动后选择**体验演示环境**，保持终端打开，按 Ctrl+C 退出。使用 `cryox-client --no-browser` 时，请在本机浏览器打开终端显示的私密链接，切勿分享。

## 安装 Linux 计算端

在 Linux 计算机器上另开终端，进入源码根目录。需要 Python 3.12 及以上版本和 util-linux 提供的 `taskset`。直接计算无需 Slurm。已安装计算端 wheel 时跳过以下源码安装步骤。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
cryox --version
cryox run --help
command -v taskset
```

用图形界面提交任务前，先[配置工作区和资源](workbench.zh-CN.md#指定工作区和模型)，在计算环境执行 `cryox agent --check`。本机计算时，确保启动客户端的终端能找到 `cryox`，或在启动前将 `CRYOX_PROGRAM` 设为计算环境中 `cryox` 的绝对路径。

| 要运行的功能 | 还需准备与验证的内容 |
|---|---|
| PyXtal | 执行 `python -m pip install -e '.[pyxtal]'`。纯生成可离线在 CPU 上运行，无需 AP 或权重。 |
| AIRSS | 安装 AIRSS 的 `buildcell` 和具备工作流接口的 AIRSSpy。确认 `command -v buildcell`、`ap run search --help` 和 `ap run relax --help` 成功。当前维护环境使用过本地补丁版本，普通上游发行版的兼容性需独立检查。 |
| TCSP | 执行 `python -m pip install -e '.[tcsp]'`。另备数据库、CIF 模板、embedding、BERTOS checkpoint 及对应词表。在第一课的工作副本中设置 `tcsp.yaml` 的 `resource_root`；内部相对资源路径均相对这个根。 |
| MatterGen | 准备官方源码、对应模式的 checkpoint 与配置、独立 Python 3.10 和兼容 CUDA/PyTorch。 |
| CrystalFlow | 准备官方源码、CSP 或 DNG 的唯一 checkpoint、配套 hparams/scaler、独立 Python 3.11 和兼容 CUDA/PyTorch。 |
| 弛豫 | 需要 AP、所选计算后端和覆盖目标元素的本地模型。使用 Symmetrix 时检查 Symmetrix 与 MACE 均已安装；先选 CPU。 |
| 匹配 | Core 和本地参考 CIF 足以运行；仅主动访问 Materials Project 时才需要网络和凭据。 |

### 外部模型环境

按[已验证的源码提交和权重](../reports/implementation/p4-deep-generators-20261119/report.md)准备资源。[环境准备记录](../reports/preparation/p4-20261118/report.md)列有 uv、PyTorch、CUDA 和 PyG 的对应版本。在**每个**独立环境完成上游安装后，从 CryoXplorer 根目录执行下面这组命令。先把 `EXT_PYTHON` 设为该环境解释器的绝对路径，将 `INVENTORY` 设为新 JSON 文件的绝对路径（父目录已存在）。

```bash
uv pip install --python "$EXT_PYTHON" --no-deps ./external/generators
"$EXT_PYTHON" external/generators/record_environment.py "$INVENTORY"
```

将实际路径写入模型 YAML 的 `runtime.python` 和 `environment_file`。Core 从源码目录的 `external/generators` 或 wheel 安装后的 `share/cryoxplorer/generators` 核对适配器源码。使用试用包时，参阅[适配器 wheel 安装与配置登记](workbench.zh-CN.md#使用-mattergen-或-crystalflow)。请在正式分配的 GPU 上执行采样，计算节点需能读取源码、权重、清单与工作目录。设备、资源或运行端发生变化时，先重新验证环境。

### 安装验证

先测试[第二课的 PyXtal 单候选](../examples/02-generate/README.zh-CN.md)，检查生成的 CELL，再用[第三课](../examples/03-relax/README.zh-CN.md)测试弛豫。首次 CPU 弛豫可能需要本机编译工具和可写的本地 JIT 缓存；遇到异常先看 `ap.log`。本教程的实测基于已准备的 Linux 环境。新机器的完整安装组合、其他操作系统和任意 GPU 型号仍需自行验证。

## 试用范围

本指南适用于私有试用包和源码，未假设已有公开的 PyPI 版本。项目尚无完整的全新环境依赖锁文件和仓库根许可证。[TCSP 声明](../src/cryoxplorer/generation/tcsp/LICENSE-TCSP.txt)仅覆盖相应的改编代码。部署前请查看[试用版验证记录](workbench-validation.zh-CN.md)。

返回[项目首页](../README.zh-CN.md)或继续阅读[命令行指南](usage.zh-CN.md)。
