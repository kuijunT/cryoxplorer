# 安装与环境检查

[English](installation.md) · [教程首页](README.zh-CN.md)

在 Linux 源码检出目录安装 Core。需要 Python 3.12 或更高版本、本地可用的 `taskset`。从维护者取得源码，在根目录执行以下命令。集群已有环境时，先确认 `cryox` 属于目标环境。

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e .
cryox --version
cryox run --help
command -v taskset
```

| 要运行的功能 | 还需准备与验证的内容 |
|---|---|
| PyXtal | 执行 `uv pip install -e '.[pyxtal]'`。纯生成可离线在 CPU 上运行，无需 AP 或权重。 |
| AIRSS | 安装 AIRSS 的 `buildcell` 和具备工作流接口的 AIRSSpy。确认 `command -v buildcell`、`ap run search --help` 和 `ap run relax --help` 成功。当前维护环境使用过本地补丁版本，普通上游发行版的兼容性需独立检查。 |
| TCSP | 执行 `uv pip install -e '.[tcsp]'`。另备数据库、CIF 模板、embedding、BERTOS checkpoint 及对应词表。在第一课的工作副本中设置 `tcsp.yaml` 的 `resource_root`；内部相对资源路径均相对这个根。 |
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

将实际路径写入模型 YAML 的 `runtime.python` 和 `environment_file`。使用可编辑安装的 Core，在正式分配的 GPU 上执行采样，计算节点需能读取源码、权重、清单与工作目录。设备、资源或运行端发生变化时，先重新验证环境。

### 安装验证

先测试[第二课的 PyXtal 单候选](../examples/02-generate/README.zh-CN.md)，检查生成的 CELL，再用[第三课](../examples/03-relax/README.zh-CN.md)测试弛豫。首次 CPU 弛豫可能需要本机编译工具和可写的本地 JIT 缓存；遇到异常先看 `ap.log`。本教程的实测基于已准备的 Linux 环境。新机器的完整安装组合、其他操作系统和任意 GPU 型号仍需自行验证。
