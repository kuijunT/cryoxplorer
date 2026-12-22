# 01 · 准备输入

[English](README.md) · [Tutorial](../../docs/README.zh-CN.md) · [02](../02-generate/README.zh-CN.md) · [03](../03-relax/README.zh-CN.md) · [04](../04-analyze/README.zh-CN.md)

在项目根目录打开 Bash，激活 Core 环境。下面的命令只执行一次，后续示例沿用同一终端。再次执行会创建独立练习目录。需长期保留时，请在持久存储上创建新的工作目录。

```bash
export EX="$PWD/examples"
export WORK=$(mktemp -d "${TMPDIR:-/tmp}/matcsg-lesson.XXXXXXXX")
cp -R "$EX/01-prepare-inputs" "$WORK/inputs"
echo "$WORK"
```

**按任务选择输入**

| 生成器 | 示例输入 | 本地另备 |
|---|---|---|
| AIRSS | `si.cell`、`formulas.csv`（Si、C） | PATH 上可用的 `ap` 和 `buildcell` |
| TCSP | `tcsp.yaml` | TCSP extra、数据库、CIF 库、嵌入、BERTOS 模型与词表 |
| PyXtal | [NaCl 配置](../generators/pyxtal.yaml) | 安装 PyXtal extra 的 Core 环境 |
| MatterGen | `mg-{base,chemical}*.yaml` | 独立 Python、源码、对应模式的权重、环境清单、正式分配的 GPU |
| CrystalFlow | `cf-{csp,dng}*.yaml` | 独立 Python、源码、成套 checkpoint/config/scaler、环境清单、正式分配的 GPU |

使用 TCSP 时，修改副本 `tcsp.yaml` 的 `resource_root`。使用 GPU 时，在 `$WORK/inputs` 对应模型 YAML 中填写四个实际路径：`source_root`、`model_dir`、`environment_file` 和 `runtime.python`。保留旁边配套的 `*-task.yaml`。模型的相对路径以模型 YAML 所在目录为准，任务的 `generator_config` 相对任务 YAML。详见[安装指南](../../docs/installation.zh-CN.md)。

示例采用安装助手的默认目录。[工作台共享配置](../../docs/workbench.zh-CN.md#一次配置同一生成器的多个模型)选择 Python 环境和项目目录，例如 `~/packages/mattergen`。CLI 的 `model_dir` 要包含具体模型名，例如 `~/packages/mattergen/checkpoints/chemical_system` 或 `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20`。已有权重若在旧的 `model/` 下，直接把 YAML 改成实际路径即可。

分析用的 `references.csv` 按 CSV 所在目录读取 `NaCl.cif`。这是教学用理想岩盐结构：取边长 5.64 Å 的立方晶胞，用两套面心立方子晶格列出八个位点。研究中请替换为来源可追溯的实测或计算参考结构。
