# CryoXplorer 代码审查修复报告

此次复查基于 `34be74124b` 的干净工作树。修复了本地执行器无法解析类型注解、无效模型配置产生不明确异常，以及 CSP 分析脚本默认将 Matplotlib 配置写到共享临时路径的问题。新建模型生成任务额外记录上游源码工作树的修改状态。CrystalFlow 两套官方模型均不兼容当前环境的受限反序列化，加载路径沿用现有实现。

原始基线和命令见 [2026-11-24 审查报告](code-review-20261124.md)。

## 修复与验证证据

| 项目 | 根因和改动 | 验证 |
|---|---|---|
| 本地执行器 | 延迟注解引用未导入的 `Path`。补齐导入。 | 修复前 `typing.get_type_hints(execute_local)` 得到 `NameError`，新增测试断言 `root` 解析为 `pathlib.Path`。 |
| Matplotlib 配置 | 分析脚本指定全用户共用的 `/tmp/csp-analysis-mpl`，不同用户可能争用配置和字体缓存。移除此默认值及生成报告中的共用缓存命令。 | 使用临时 XDG 环境，分别验证默认用户配置路径与显式 `MPLCONFIGDIR`。两种配置各生成一张合成数据 PNG。 |
| 生成器源码来源 | 固定 commit 无法反映未提交的本地改动。在新 run 的有效生成器配置中增加 `source_changes`，映射为相对源码路径与 Git 两位状态，`source_commit` 保存实际 HEAD。扫描范围对齐现有模型 Adapter 的 Python/YAML 源码资源。 | 两个临时 Git 库分别验证干净目录、同一 HEAD 下的已修改文件、带空格的未跟踪文件、排除模型文件及恢复资源哈希校验。 |
| 模型 YAML | 安全解析可返回空值或非映射，旧路径会直接索引或调用 `.get()`。先逐层检查结构，使用明确的配置错误。 | MatterGen 与 CrystalFlow 各验证空 YAML、列表和缺少有效嵌套映射。 |
| Workflow | 在已有语义下显式收窄可选输入路径和 AP 退出结果。仅在结果可用于终态提交时访问它。 | 依赖现有生成、弛豫、回放、取消与恢复断言检验等价行为。 |
| 构建副本 | 检查到 `external/generators/build/lib/` 中 3 个 Git 已跟踪的副本，与正式文件逐字节一致。Setuptools 以顶层 `py-modules` 为源码。 | 静态检查排除了重复目录。从 Git 索引移除并新增精确忽略规则是独立清理项，待授权。 |

主要代码位置为 [本地执行器](../../src/cryoxplorer/execution.py)、[分析脚本](../../scripts/report_csp_analysis.py)、[资源核对](../../src/cryoxplorer/generation/deep_resources.py)、[MatterGen](../../src/cryoxplorer/generation/mattergen.py)、[CrystalFlow](../../src/cryoxplorer/generation/crystalflow.py)、[Workflow](../../src/cryoxplorer/workflow.py)。新增断言在 [本地执行测试](../../tests/unit/test_execution.py) 与 [生成器测试](../../tests/unit/test_deep_generators.py)。对实质修改文件执行了导入排序，并移除 Workflow 的一处未使用导入。

源码状态是准备时的记录。模型和源码文件仍用现有哈希检查。已创建的 MatterGen 或 CrystalFlow run 可能因锁定了这次修改前的 Core Adapter 和资源模块哈希而拒绝用新版继续运行。继续旧 run 需要与其冻结摘要相符的版本。新旧任务的记录读取遵循现有 schema。

## CrystalFlow 模型加载

现有 CrystalFlow 环境为 PyTorch `2.3.1+cu121`、Lightning `2.3.2`。实际核对官方发行包中 CSP 与 DNG 文件展开后的 **10 个 SHA256**，结果均与模型准备清单一致。命令使用现有外部环境、CPU 和只读模型文件。 [准备与摘要清单](../preparation/p4-20261118/report.md)

| 模型 | `torch.load(..., map_location="cpu", weights_only=True)` | 上游 `load_model(..., load_data=False)` 与权重一致性 |
|---|---|---|
| CSP-mp-20 | checkpoint 含 `omegaconf.dictconfig.DictConfig`，拒绝加载。3 个 scaler 含 `diffcsp.common.data_utils.StandardScalerTorch`，均拒绝。 | CPU 加载成功，107 个 state_dict 条目与原张量逐项相等，`pred_type=False`，三个 scaler 分别为 `StandardScalerTorch`、`list`、`StandardScalerTorch`。 |
| DNG-mp-20 | checkpoint 和 3 个 scaler 与 CSP 同类受限加载错误。 | CPU 加载成功，116 个条目逐项相等，`pred_type=True`，三个 scaler 类型与 CSP 一致。 |

上游先让 Hydra 实例化 `hparams.yaml` 中配置的对象，再运行 Lightning checkpoint 恢复和三个 scaler 的 `torch.load`。CryoXplorer 的第二次读取只用于比对 `state_dict`。直接切换这个调用会拒绝两套官方权重，其他加载步骤仍在此前发生。Lightning 提示权重由 2.4.0 生成，当前 CPU 加载兼容性已实测。保留可信模型包边界，首次使用由操作者核对上游发行包来源及摘要。若要接收第三方模型包，应独立设计仅接收张量和受验证数据的加载路径，同时限制 Hydra 配置能实例化的对象。 [外部 Adapter](../../external/generators/cryox_crystalflow.py#L29)

## 静态检查

工具来自 `/home/taokuijun/.Structure-search`。Ruff 0.17.6、Pyright 1.1.414、Bandit 1.9.4。使用原审查口径和临时 Pyright 配置。检查包含新增和修改的源码，并核对了暂存区和未暂存 diff。

| 检查 | 修复前 | 修复后 |
|---|---:|---:|
| Ruff lint | 210 | 197 |
| Ruff F821 | 1 | 0 |
| Ruff 全仓格式检查 | 113 / 135 文件 | 113 / 135 文件 |
| Pyright Core 与脚本 | 111 | 89 |
| Pyright MatterGen 外部环境 | 6 | 6 |
| Pyright CrystalFlow 外部环境 | 5 | 5 |
| Bandit 高 / 中 / 低 | 0 / 4 / 22 | 0 / 3 / 24 |

Pyright 的已修复项集中在未导入的类型符号、模型配置类型和 Workflow 可选值收窄。剩下的 89 条 Core 诊断包括 54 条属性访问、23 条参数类型、5 条调用签名和 7 条可选值诊断。ASE 单结构读取的联合返回类型、CASTEP calculator 类型、pandas 动态列与 SciPy 统计返回类型需要按实际接口判断。匹配与筛选的若干可选值已有前置校验，工具无法从分支关系推导具体类型。两次外部扫描对共用 CELL 导出模块有重叠。保留尚未逐项复现的诊断，未增加任何忽略规则。工作树中的 Pyright 环境解析沿用显式 site-packages 和上游源码目录，避免把虚拟环境探测失败当成项目错误。Ruff 的 F821 清零。新增的两条 TRY004 对应无效模型配置一律走 CLI 使用的 `ValueError` 错误类型。

Bandit 不再报告共享 Matplotlib 路径。新增两条低等级提示 B603 和 B607，均来自新增的 Git 状态查询。该调用使用参数列表和已有的 Git PATH 约定。剩余中等级包括 CrystalFlow 的实际加载边界、已有保护的 Symmetrix 缓存检查，以及本地 BERTOS `local_files_only=True` 的远程下载误报。

```bash
ruff check src tests scripts examples external/generators --exclude build --output-format json
ruff format --check src tests scripts examples external/generators --exclude build
bandit -q -r src scripts examples external/generators -x external/generators/build -f json
pyright --project <分环境临时配置> --outputjson
python -m pip check
pip-audit --local --progress-spinner off --timeout 5 --cache-dir <临时目录> -f json
git diff --check
```

SonarQube 在项目中没有可用配置。本次工具检查未安装或升级软件。

## 依赖安全与审批项

联网复查的 Core 环境仍为 **307 个条目、27 个包、338 条原始通报**。按包名和 ID 去重后有 **241 条**。别名可能跨 ID 重复，表内版本是通报中的修复版本。 `airsspy`、`cryoxplorer`、`matchest`、`symmetrix` 无法以其本地版本在 PyPI 审计。 `pip check` 通过。 [逐条通报、别名及修复版本](code-review-fixes-20261124-advisories.csv)

| 包 | 用途和已核对的触发条件 | 在 CryoXplorer 中的结论 |
|---|---|---|
| PyTorch 2.9.1 | Core 的 TCSP 可选推理依赖，弛豫后端也使用 PyTorch。通报涉及加载本地模型、JIT 和 LSTM 相关调用。受限反序列化实现也有通报。 | 本地模型加载是实际入口。TCSP 走本地 Transformers 模型，AP 弛豫使用指定 checkpoint。各通报涉及的具体加载器和操作未全在该路径证实。独立 CrystalFlow 的 2.3.1 兼容性结果另见上节，Core 审计结果不能用于推断外部环境。 |
| requests 2.32.5 / urllib3 2.6.2 | `mp-api` 使用 Requests Session，urllib3 提供 HTTP 传输。Requests 通报触发点为 ZIP 路径提取；urllib3 通报涉及流式解压、低层跨源重定向及 HTTPS 代理 TLS 设置。 | 显式在线 MP 查询实际可达 HTTP 客户端。项目源码及所查 MPRester 实现未发现使用 ZIP 提取或直接调用通报列出的低层 ProxyManager 重定向。恶意响应、代理和特定 TLS 配置受部署影响。离线生成和匹配无此 MP 网络路径。 |
| aiohttp 3.13.3 | 环境内异步 HTTP 依赖。通报涉及客户端响应解压、重定向、Cookie、DNS 及服务端请求、multipart 和 WebSocket。 | CryoXplorer CLI 未创建 aiohttp 服务，所查在线 MP 入口走 Requests。其他安装组件启用 aiohttp 的路径证据不足。 |
| GitPython 3.1.45 | 环境间接依赖。通报涉及克隆、配置、归档、子模块、引用解析及允许用户控制参数的写操作。 | 项目生成器来源核对通过系统 `git` 的固定参数调用。未发现 GitPython API 入口。Notebook 或其他工具处理不可信仓库时，需按实际启用的功能判断。 |
| Pillow 12.0.0 | Matplotlib 等的图像依赖。通报涉及解析不可信图像、字体、元数据、部分图像操作和输出编码器，部分限定操作系统或 native codec。 | 报告脚本由数值数据绘制自己的图，不使用任意用户提供的图像、字体或现有 PDF 追加路径。Notebook 或其他图片工具打开第三方文件时风险条件不同。 |
| JupyterLab 4.5.1 / Jupyter Server 2.17.0 / Tornado 6.5.4 | 交互式开发环境。通报涉及 notebook 内容渲染、请求来源和路径、Cookie、WebSocket、表单及反向代理或 HTTP 客户端配置。 | Core CLI 不启动 Notebook 服务。启用 Jupyter 服务、从浏览器渲染不可信 notebook 或暴露给其他用户时应优先评估。 |
| Mistune 3.2.0 | 开发环境的 Markdown 解析器。通报涉及 HTML、数学或指令渲染、恶意文档导致的资源耗尽。 | 报告脚本写 Markdown 文件，未调用 Mistune 解析不可信文档。使用 notebook 转换或展示第三方资料时属于另一条路径。 |
| pymongo 4.17.0 | 环境内数据库客户端。所查 emmet-core 声明在可选 extra 里。通报涉及客户端加密 KMS、GridFS ID、连接字符串拆分及 BSON 编解码。 | 项目路径使用 MP HTTP API，未看到 MongoDB 或 GridFS 入口。处理不可信连接字符串或 BSON 的环境组件需分别评估。 |
| filelock 3.20.1 | Torch 和 Hugging Face Hub 依赖，通报针对特定锁实现、路径和平台。 | CryoXplorer Workflow 使用自己的 `fcntl` 锁。TCSP 已有本地模型，Hugging Face Hub 下载缓存调用属于不同路径。Torch 或其他组件若锁定其他用户可写路径时需单独核对。 |

**待批准事项。** 若升级，分开验证三个组合。先在隔离副本评估 `requests`、`urllib3` 与 MP 客户端兼容性，再验证 Jupyter/Pillow 等实际启用的开发工具。PyTorch 应单独检查 TCSP、ASE/MACE、Symmetrix、Torch-Sim 与模型格式，并核对独立 GPU 环境的 CUDA、PyG、Lightning 和 scaler 兼容性。可先评估通报列出的 Requests 2.33.0、urllib3 2.8.0。PyTorch 的通报分别列出 2.10.0、2.13.0，也有未列修复版本的条目。每个组合仍需确认实际可安装版本并复跑审计，随后做相应的 MP 查询、模型加载或弛豫回归。未批准软件包变更，依赖通报均保留。

## 回归验证

专项回归覆盖 `test_execution.py`、`test_deep_generators.py`、`test_external_generator.py`、`test_task_recovery.py`，**63 通过、0 失败、0 跳过**，耗时 76.36 秒。新增的来源测试初跑发现夹具缺少 `sources` 字段，补齐后通过。已有四份 MatterGen 和 CrystalFlow task YAML 使用实际资源再次解析成功，四份配置的源码状态均为空。模型与打包产物出现在 Git 状态中的变化按资源规则处理。

专项执行 `python -m pytest --import-mode=importlib -q -p no:cacheprovider tests/unit/test_execution.py tests/unit/test_deep_generators.py tests/unit/test_external_generator.py tests/unit/test_task_recovery.py`。

全量使用原报告的 Pytest 9.1.1、pytest-cov 7.1.0 与 coverage 7.17.5 口径。使用显式关闭原生 opt-in 的临时测试环境，保留同样的覆盖率范围。

```bash
audit_dir=$(mktemp -d)
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export CRYOX_RUN_PYXTAL_INTEGRATION=0 CRYOX_RUN_AP_INTEGRATION=0
export CRYOX_RUN_TCSP_EXPORT_INTEGRATION=0 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=0
COVERAGE_FILE="$audit_dir/.coverage" python -m pytest --import-mode=importlib -q -ra -p no:cacheprovider \
  --cov=cryoxplorer --cov-branch --cov-report=term-missing \
  --cov-report="json:$audit_dir/coverage.json" --junitxml="$audit_dir/junit.xml"
```

| 指标 | 原审查基线 | 修复后 |
|---|---:|---:|
| 通过 / 失败 / 跳过 | 599 / 0 / 8 | **608 / 0 / 8** |
| 语句覆盖率 | 84.87% | **85.46%**（3,891 / 4,553） |
| 分支覆盖率 | 77.60% | **78.26%**（1,440 / 1,840） |
| 耗时 | 327.46 秒 | 380.68 秒 |

本轮新增 9 个参数化测试项。两条警告与原审查相同，来自 CIF 坐标修约和 TCSP 负向用例。原审查的覆盖率采自当时工作树，静态基线在本轮当前 HEAD 上重跑。相同覆盖率口径未插桩独立 worker 和 Bridge 子进程。

8 个跳过项均为需要显式启用的原生集成测试。全量回归包含 AIRSS、TCSP、候选冻结与提交、Workflow 和 Records、本地与模拟 Slurm、ASE/Symmetrix/Torch-Sim 接口测试。独立进行了两套 CrystalFlow 真实权重的 CPU 加载。GPU 采样、真实 Slurm 提交和原生 AP 弛豫本轮未执行。全量通过与 `git diff --check` 通过。待处理事项为 CrystalFlow 可信输入边界、已确认的依赖通报、跟踪中的重复构建副本，以及静态分析剩余诊断。
