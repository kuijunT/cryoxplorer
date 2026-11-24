# CryoXplorer 代码审查与测试报告

审查日期为 2026-11-24（Asia/Shanghai）。本次基于 Git HEAD `82c7fdeb7fad3717b6c9741215f7c8a7d32afb60` 和当时工作树，包含尚未提交的 PyXtal、MatterGen、CrystalFlow 及运行时调整。暂存区为空。逐项检查了跟踪文件的变更和相关新增源码。交付范围为本审查报告。

## 优先处理的发现

| 优先级 | 发现 | 影响和验证 |
|---|---|---|
| 高（有条件） | CrystalFlow 从模型目录读取 checkpoint，`torch.load(...)` 未显式设置 `weights_only`，而且此前已经调用上游 `load_model`。见 [CrystalFlow Adapter](../../external/generators/cryox_crystalflow.py#L29)。 | 当前配套 PyTorch 2.3.1。上游 `scripts/eval_utils.py:93–119` 还通过 Hydra 实例化配置，用 Lightning 加载 checkpoint，并对三个 scaler 使用 `torch.load`。只应加载来源可信的配置、checkpoint 和 scaler。运行时哈希约束同一次 run 的文件一致性，首次使用前的可信来源仍需独立验证。后续修复需一并核对上游加载路径和真实权重兼容性。本次按源码和 Bandit 识别风险，使用既有可信模型记录判断适用范围。 |
| 中 | 外部源码的固定版本检查只取 Git HEAD，随后对工作树中的实际文件计算资源摘要。见 [资源校验](../../src/cryoxplorer/generation/deep_resources.py#L23)。 | 同一个 commit 下的本地修改可进入新 run，恢复时则依赖被冻结的实际哈希。报告“固定 commit”时应同时保留工作树状态和摘要。 |
| 低，已复现 | `execute_local` 的注解使用 `Path`，模块缺少导入。见 [本地执行器](../../src/cryoxplorer/execution.py#L64)。 | 常规调用受延迟注解保护。用 `typing.get_type_hints(execute_local)` 实测得到 `NameError: name 'Path' is not defined`，会影响读取运行时类型注解的工具。 |
| 低 | 分析脚本默认使用共享 `/tmp/csp-analysis-mpl` 作为 Matplotlib 配置目录。见 [分析脚本](../../scripts/report_csp_analysis.py#L14)。 | 多用户环境中可能发生预创建或配置冲突。程序调用方可用进程环境变量覆盖该路径。 |
| 低 | `external/generators/build/lib/` 的三个构建副本目前和源码字节相同，并出现在未跟踪文件中。 | 扫描以源文件为准。发布或提交前应避免携带容易滞后的构建副本。 |

Bandit 的另外两条中等级告警需结合调用条件理解。BERTOS 先检查本地目录并使用 `local_files_only=True`，B615 的远程下载场景不符合当前代码。Symmetrix 的 B108 命中 `/tmp`，代码已检查链接、所有者及权限，并进行原子重命名探测。低等级报告主要来自进程调用、临时路径和其他需要结合上下文核查的规则。见 [BERTOS 加载](../../src/cryoxplorer/generation/tcsp/bertos.py#L21)及 [Symmetrix 缓存](../../src/cryoxplorer/ap.py#L28)。

## 工具和执行范围

使用项目环境 `/home/taokuijun/.Structure-search`，Python 3.12.9。检查源码、数据导入与匹配筛选、生成器注册与 Bridge、Workflow/Records、本地与 Slurm 相关调用，以及伴随的脚本、示例和测试。二进制、实验产物及重复构建副本不属于检查范围。Ruff 另检查了 tests 中 notebook 的代码单元，未执行 notebook。

| 工具 | 结果 |
|---|---|
| Ruff 0.17.6 | Lint **210 条**，按目录为 `src` 73、`tests` 108、`scripts` 23、`external` 6。最多的是 103 条导入排序与 28 条未使用导入。另确认 1 条 F821。格式检查的 135 个文件中，113 个会被重新格式化，22 个已符合当前设置。 |
| Bandit 1.9.4 | **4 中、22 低、0 高**，扫描约 7,935 行代码。中等级为 CrystalFlow B614、BERTOS B615 和两个 B108。 |
| pip-audit 2.10.1 | 在可访问 PyPI 后完成 Core 环境审计，见下表。 |
| pip check | 当前 Core 环境的依赖声明一致性检查通过。 |
| SonarQube | 未发现项目配置或可用的 `sonar-scanner`。 |
| Git | `git diff --check` 通过。 |

执行的命令从项目根目录运行，先激活项目环境。Bandit 的输出保留报告中使用的严重度分类。Pyright 初次探测解释器失败并错误回退到 3.14，产生大量导入噪声，最终改用临时配置显式指定 Python 版本与依赖搜索路径。

```bash
ruff check src tests scripts examples external/generators --exclude build --output-format json
ruff format --check src tests scripts examples external/generators --exclude build
bandit -r src scripts examples external/generators -x external/generators/build -f json
pip-audit --local --progress-spinner off --timeout 5 --cache-dir <临时缓存目录> -f json
python -m pip check
git diff --check
```

## 依赖漏洞审计

PyPI 返回 **338 条通报记录**，覆盖 **27 个软件包**。按「包名 + 通报 ID」去重为 **241 条**，不同 ID 仍可能指向同一问题。307 个环境条目中有 4 个无法查询，分别为 `airsspy`、`cryoxplorer`、`matchest`、`symmetrix`。审计对象是当前已安装的 Core 环境，包含 notebook 和审查工具依赖。通报数用于排查优先级，实际可达性取决于包的使用方式。

| 包 | 实装版本 | 通报记录 | 去重 ID |
|---|---:|---:|---:|
| `aiohttp` | 3.13.3 | 65 | 41 |
| `anyio` | 4.12.0 | 2 | 2 |
| `bleach` | 6.3.0 | 3 | 3 |
| `certifi` | 2025.11.12 | 2 | 1 |
| `dnspython` | 2.8.0 | 2 | 2 |
| `filelock` | 3.20.1 | 4 | 3 |
| `fsspec` | 2025.12.0 | 1 | 1 |
| `gitpython` | 3.1.45 | 46 | 34 |
| `hydra-core` | 1.3.2 | 2 | 2 |
| `idna` | 3.11 | 2 | 1 |
| `jupyter-server` | 2.17.0 | 13 | 8 |
| `jupyterlab` | 4.5.1 | 17 | 12 |
| `mistune` | 3.2.0 | 32 | 19 |
| `msgpack` | 1.2.1 | 1 | 1 |
| `multidict` | 6.7.1 | 1 | 1 |
| `nbconvert` | 7.16.6 | 7 | 4 |
| `orjson` | 3.11.5 | 1 | 1 |
| `pillow` | 12.0.0 | 79 | 61 |
| `pydantic-settings` | 2.14.0 | 1 | 1 |
| `pygments` | 2.19.2 | 2 | 1 |
| `pymongo` | 4.17.0 | 5 | 5 |
| `requests` | 2.32.5 | 2 | 1 |
| `setuptools` | 80.9.0 | 3 | 2 |
| `soupsieve` | 2.8.1 | 10 | 8 |
| `torch` | 2.9.1 | 5 | 5 |
| `tornado` | 6.5.4 | 21 | 15 |
| `urllib3` | 2.6.2 | 9 | 6 |

与当前科研流程关系较近的环境依赖包括 `torch`、`requests`、`urllib3`、`pymongo` 和 `filelock`。评估升级时需核对对应通报的适用条件、科学运行依赖与回归结果。

## Pyright 类型检查

| 运行环境 | Python 目标 | 文件数 | 错误 | 警告 |
|---|---:|---:|---:|---:|
| Core 与脚本 | 3.12 | 64 | 111 | 0 |
| MatterGen 外部适配 | 3.10 | 3 | 6 | 0 |
| CrystalFlow 外部适配 | 3.11 | 2 | 5 | 0 |

Core 较多的诊断为 `reportAttributeAccessIssue` 54 条、`reportArgumentType` 29 条、`reportOptionalSubscript` 12 条、`reportCallIssue` 7 条、`reportOptionalMemberAccess` 6 条。

执行形式为 `pyright --project <临时配置 JSON> --outputjson`（Pyright 1.1.414）。Core 临时配置的 `include` 指向 `src`、`scripts` 和 `examples/04-analyze/summarize.py`，`extraPaths` 含 `src`、`scripts` 和 Core 环境 site-packages。外部两轮分别只包含对应 Adapter 及共用 `cryox_cells.py`，MatterGen 轮也包含环境清单脚本。依赖解析路径对应两个既有独立环境，以及相应上游源码。共用 CELL 导出中的 ASE 类型接口和可选值告警在两轮中有重叠。

人工核查保留了运行路径差异。比如 `select` 只有在实际复制后才使用目标路径，Pyright 无法从返回列表推导参数非空。与此相比，`execute_local` 的缺失符号已独立复现。其余类型报告需按所在分支逐项归类。见 [筛选 CLI](../../src/cryoxplorer/evaluation/selection_cli.py#L48)。

## 回归测试与覆盖率

以 pytest 9.1.1、pytest-cov 7.1.0 和 coverage 7.17.5 执行 pytest 配置定义的 `tests/unit` 与 `tests/integration`。原生集成测试按现有显式 opt-in 条件处理。测试同时包含命令行、本地与 Slurm 模拟、候选冻结、取消恢复与结果校验。

```bash
audit_dir=$(mktemp -d)
export COVERAGE_FILE="$audit_dir/.coverage"
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export CRYOX_RUN_PYXTAL_INTEGRATION=0 CRYOX_RUN_AP_INTEGRATION=0
export CRYOX_RUN_TCSP_EXPORT_INTEGRATION=0 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=0
python -m pytest --import-mode=importlib -q -ra -p no:cacheprovider \
  --cov=cryoxplorer --cov-branch --cov-report=term-missing \
  --cov-report="json:$audit_dir/coverage.json" --junitxml="$audit_dir/junit.xml"
```

共收集 **607 项**，**599 通过、0 失败、8 跳过**，耗时 **327.46 秒**，产生 2 条警告，分别来自 CIF 小数坐标修约和 TCSP 负向用例中缺失的待替换元素。8 个跳过项为 1 个原生 Workflow、4 个 PyXtal、2 个 TCSP 导出和 1 个 TCSP Workflow 集成用例。用例分别要求真实 AIRSS/AP、PyXtal、模型或本地 TCSP 数据的显式启用。

| 覆盖范围 | 语句覆盖 | 分支覆盖 |
|---|---:|---:|
| Core 整体 | 84.87%（3,847 / 4,533） | 77.60%（1,417 / 1,826） |
| Workflow | 89.60% | 81.68% |
| Records | 87.94% | 79.55% |
| 本地执行器 | 94.04% | 81.48% |
| 结构匹配 | 89.80% | 81.97% |
| PyXtal Core 适配器 | 96.77% | 91.67% |
| MatterGen Core 适配器 | 26.83% | 12.50% |
| CrystalFlow Core 适配器 | 69.57% | 66.67% |

coverage 文本表的 **83%** 合并计算已覆盖的语句与分支。`generation/bridge.py` 和顶层 `worker.py` 显示 0%，因为这次统计未配置独立 worker/Bridge 子进程插桩。测试中仍有对这些进程的启动、退出、结果与清理断言。外部模型环境的采样实现也在 Core 覆盖率分母之外。

## 本次验证边界

完整回归通过，静态检查和漏洞审计仍有待处理项。此次验证针对当前工作树与 Core 环境。真实 GPU、Slurm 提交、原生生成或弛豫集成、独立模型环境的联网依赖审计，以及源码之外的本地二进制安全验证均未执行。现有实验数据与实测快照保留为各自运行的证据。
