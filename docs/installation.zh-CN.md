# 安装与环境检查

[English](installation.md) · **简体中文** · [教程首页](README.zh-CN.md)

| 使用目标 | 在哪里安装 |
| --- | --- |
| 体验演示或管理远程任务 | 向维护者获取适合个人电脑的MATCSG 1.0.0 发行包和 `SHA256SUMS`，[核对、解压并启动](workbench.zh-CN.md#第一次打开)。压缩包已包含客户端运行环境和网页资源。 |
| 从源码运行浏览器版 | 在个人电脑上[构建前端并安装 Python 客户端](#从源码启动工作台)。 |
| 用图形界面或命令行进行真实计算 | 在 Linux 计算机器上[安装计算端 wheel 或准备离线环境](workbench.zh-CN.md#准备真实-linux-计算环境)，也可[从源码安装计算端](#安装-linux-计算端)。按所选方法另备工具、数据和权重。 |

本机 Linux 计算需要同时安装客户端和计算端。远程连接需要系统 OpenSSH 客户端。演示使用模拟数据，只需客户端。

## 从源码启动工作台

使用有权限访问的[私有仓库](https://github.com/kuijunT/cryoxplorer)或维护者提供的源码包。以下示例在 Linux 的 Bash 终端运行，需 Python 3.12 及以上版本、Node.js 24 及以上版本和 npm。首次安装需能访问软件源或已准备好的镜像。从项目根目录开始，单独建立客户端环境。

```bash
python3.12 -m venv "$HOME/.venvs/matcsg-client"
source "$HOME/.venvs/matcsg-client/bin/activate"
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
python -m pip install -e ./client
matcsg-client
```

构建会把页面写入 `client/src/matcsg_client/static/`。修改前端后重新构建。启动后选择**体验演示环境**，保持终端打开，按 Ctrl+C 退出。使用 `matcsg-client --no-browser` 时，请在本机浏览器打开终端显示的私密链接，切勿分享。

## 安装 Linux 计算端

在 Linux 计算机器上另开终端，进入源码根目录。需要 Python 3.12 及以上版本和 util-linux 提供的 `taskset`。直接计算无需 Slurm。已安装计算端 wheel 时跳过以下源码安装步骤。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
matcsg --version
matcsg run --help
command -v taskset
```

**已有 Python 环境。** 可以跳过上面的创建环境和激活步骤，先激活已有环境，再从仓库根目录执行 `python -m pip install -e .`。可编辑安装直接加载当前工作树中的 Python 源码。更换工作树、修改依赖或命令入口后需要重新安装。若有旧作业在运行，请保留原环境，另建新环境。

```bash
python -c "import sys, matcsg; print(sys.executable); print(matcsg.__file__)"
command -v matcsg
matcsg --version
python -m pip check
```

核对解释器和 `matcsg` 都来自目标环境，源码路径指向当前仓库的 `src/matcsg/__init__.py`，版本为 `matcsg 1.0.0`。从源码运行本机工作台时，可在计算端环境中先执行 `export MATCSG_PROGRAM="$(command -v matcsg)"`，再在同一终端激活客户端环境并运行 `matcsg-client`。

用图形界面提交任务前，先[配置工作区和资源](workbench.zh-CN.md#指定工作区和模型)，在计算环境执行 `matcsg agent --check`。本机计算时，确保启动客户端的终端能找到 `matcsg`，或在启动前将 `MATCSG_PROGRAM` 设为计算环境中 `matcsg` 的绝对路径。

| 要运行的功能 | 还需准备与验证的内容 |
|---|---|
| PyXtal | 执行 `python -m pip install -e '.[pyxtal]'`。纯生成可离线在 CPU 上运行，无需 AP 或权重。 |
| AIRSS | 另装 AIRSS 的 `buildcell`，用 `command -v buildcell` 核对路径。向维护者获取带 `ap run` 接口的 AIRSSpy 构建，见[版本核对](#airsspy-与零压弛豫)。 |
| TCSP | 执行 `python -m pip install -e '.[tcsp]'`。另备数据库、CIF 模板、embedding、BERTOS checkpoint 及对应词表。在第一课的工作副本中设置 `tcsp.yaml` 的 `resource_root`；内部相对资源路径均相对这个根。 |
| MatterGen | 准备官方源码、对应模式的 checkpoint 与配置、独立 Python 3.10 和兼容 CUDA/PyTorch。 |
| CrystalFlow | 准备官方源码、CSP 或 DNG 的唯一 checkpoint、配套 hparams/scaler、独立 Python 3.11 和兼容 CUDA/PyTorch。 |
| 弛豫 | 需要 AP、所选计算后端和覆盖目标元素的本地模型。使用 Symmetrix 时检查 Symmetrix 与 MACE 均已安装；先选 CPU。 |
| 匹配 | Core 和本地参考 CIF 足以运行；仅主动访问 Materials Project 时才需要网络和凭据。 |

### AIRSSpy 与零压弛豫

**升级 AIRSSpy 仍无法在 Symmetrix 中直接实现零外压全晶胞弛豫。** 截至 2026-12-20，已核对的两个 0.1.4 构建都在 `0 GPa` 时固定晶胞，只优化原子位置。MATCSG 默认的 `0.001 GPa`（1 MPa）允许体积和形状一起变化，属于正外压。实验要求严格零外压时，需使用能单独开启变胞优化的实现，并检查应力和晶格轨迹。

| AIRSSpy 来源 | 对 MATCSG 的影响 |
|---|---|
| [PyPI 0.1.3](https://pypi.org/project/airsspy/0.1.3/) | 截至核对日的最新发行版。wheel 缺少 `ap` 命令入口和 ML 弛豫模块。仅从 PyPI 安装无法获得本项目需要的接口。 |
| [上游 develop 的 0.1.4，提交 a5bacd9](https://github.com/zhubonan/airsspy/blob/a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90/src/airsspy/jf/ml_runners.py#L512-L521) | Symmetrix 和 ASE/MACE 共用 ASE 弛豫逻辑，只有正外压才启用晶胞优化。 |
| 本机带补丁的 0.1.4 | 同样的压力行为。与上游同版本号、不同源码。已有可用环境应保留，尤其是运行中或排队中的作业。 |

**版本对照**　工作台、Linux 计算端和生成器适配器应来自同一发行版。以下是历史 Linux CPU 对照环境，不能当作全新安装的依赖锁。

| 用途 | 实测版本 |
|---|---|
| 计算环境 | Python 3.12.9、ASE 3.26.0、NumPy 2.4.4 |
| Symmetrix 与 MACE-128-L1 | `symmetrix-xl 0.1.1`、`mace-torch 0.3.15`、PyTorch 2.9.1（本机构建 `2.9.1+cu128`，用 CPU 运行） |
| 可选 torch_sim | 环境中另有 `torch-sim-atomistic 0.6.1`。该后端走独立的晶胞处理路径，本次未实测。 |

`symmetrix-xl` 提供名为 `symmetrix` 的 Python 模块。检查实际加载路径，不要为补齐名称再装同名发行包。上游 [0.1.4 的 mace 和 symmetrix 可选依赖](https://github.com/zhubonan/airsspy/blob/a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90/pyproject.toml#L56-L68)在 Python 3.12 及以上要求 `mace-torch>=0.3.16`。直接安装这些可选依赖可能替换实测的 0.3.15。

在实际计算所用的 Linux 环境执行下列只读检查。纯生成只需核对可执行文件和帮助。下方 Python 代码针对 Symmetrix 环境，应使用 `ap` 启动器对应的解释器。若另行指定 `--ap-executable`，请核对该启动器。

```bash
command -v matcsg
matcsg --version
command -v ap
ap run search --help
ap run relax --help
python - <<'PY'
import hashlib
import sys
from importlib.metadata import version
from pathlib import Path

import symmetrix
from airsspy.jf import ml_runners

print("Python", sys.version.split()[0], sys.executable)
for name in ("airsspy", "ase", "symmetrix-xl", "mace-torch", "torch", "numpy"):
    print(name, version(name))
print("symmetrix", symmetrix.__version__, symmetrix.__file__)
runner = Path(ml_runners.__file__)
print(runner, hashlib.sha256(runner.read_bytes()).hexdigest())
PY
```

用输出中的 `ml_runners.py` 摘要对照[实测记录](validation/workbench.zh-CN.md#零外压与晶胞自由度)。将来测试候选新版本时，另建独立环境，保留旧环境。用同一个有应变的输入重放，核对晶格矩阵和残余应力。仅看到 `CONVERGED` 不能证明晶胞参与了优化。

### 外部模型环境

MatterGen 和 CrystalFlow 各用一个独立环境。按[分步安装教程](generator-installation.zh-CN.md)选择 Python 环境和项目目录，检查后每个生成器保存一次。安装额外权重后重新识别即可。

按[模型环境说明](maintenance/model-environments.md)中的源码提交和权重摘要准备资源。文中列有 uv、PyTorch、CUDA 和 PyG 的对应版本。在**每个**独立环境完成上游安装后，从 MATCSG 根目录执行下面这组命令。先把 `EXT_PYTHON` 设为该环境解释器的绝对路径，将 `INVENTORY` 设为新 JSON 文件的绝对路径（父目录已存在）。

```bash
uv pip install --python "$EXT_PYTHON" --no-deps ./external/generators
"$EXT_PYTHON" external/generators/record_environment.py "$INVENTORY"
```

将实际路径写入模型 YAML 的 `runtime.python` 和 `environment_file`。Core 从源码目录的 `external/generators` 或 wheel 安装后的 `share/matcsg/generators` 核对适配器源码。使用试用包时，参阅[适配器 wheel 安装与配置登记](workbench.zh-CN.md#使用-mattergen-或-crystalflow)。请在正式分配的 GPU 上执行采样，计算节点需能读取源码、权重、清单与工作目录。设备、资源或运行端发生变化时，先重新验证环境。

### 安装验证

先测试[第二课的 PyXtal 单候选](../examples/02-generate/README.zh-CN.md)，检查生成的 CELL，再用[第三课](../examples/03-relax/README.zh-CN.md)测试弛豫。首次 CPU 弛豫可能需要本机编译工具和可写的本地 JIT 缓存；遇到异常先看 `ap.log`。本教程的实测基于已准备的 Linux 环境。新机器的完整安装组合、其他操作系统和任意 GPU 型号仍需自行验证。

## 试用范围

本指南适用于私有发行包和源码，未假设已有公开的 PyPI 版本。项目尚无完整的全新环境依赖锁文件和仓库根许可证。[TCSP 声明](../src/matcsg/generation/tcsp/LICENSE-TCSP.txt)仅覆盖相应的改编代码。部署前请查看[试用版验证记录](validation/workbench.zh-CN.md)。

返回[项目首页](../README.zh-CN.md)或继续阅读[命令行指南](usage.zh-CN.md)。
