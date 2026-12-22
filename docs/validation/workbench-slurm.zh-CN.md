# Slurm 资源选择与配置指引验收记录

> 历史科研与验证记录。下列版本、路径和实测结果来自 CryoXplorer，不代表 MATCSG 的验收结果。

2026-12-20 · 客户端 `0.1.9` · Linux 计算端 `0.2.0+workbench.7` · 生成器连接组件 `0.1.0+workbench.2` · Agent 协议 1

[中文使用说明](../workbench.zh-CN.md#选择-slurm-资源) · [English guide](../workbench.md#choose-slurm-resources) · [路径填写说明](../workbench.zh-CN.md#路径填到哪一层)

## 实机核对

使用解压后的 Linux 客户端、从本次 wheel 安装到隔离目录的计算端和一次性的空白用户数据，分别从客户端 API 和 Chromium 查询当前服务器。首次读取和手动刷新结果一致，返回 1 个可见账户，默认账户为 `local`，无查询警告。下表是验证时的配置快照。节点数量和显卡数不表示空闲数或可用配额。

| 分区 | 状态 | 节点 | 有显卡的节点 | 读到的 GPU 型号 |
|---|---|---:|---:|---|
| `normal` | 启用，集群默认 | 13 | 3 | 4080、A4500 |
| `gpu` | 启用 | 5 | 5 | 4090、5090、A5000、A5000NVLink、A6000、PRO6000 |
| `normal_borrowed` | 启用 | 2 | 2 | 5090 |

实机页面首次进入 CPU 任务时选中 `normal`，没有 GPU 申请。切到 GPU 时推荐 `gpu` 和不限型号的 1 张卡。切换分区后型号列表随之改变。选中 A5000NVLink 并刷新后，选项值仍为 `a5000nvlink`。测试只允许读取集群信息，未点击节点申请、保存真实配置、试算或提交实验。

原实机截图保存在 Git 标签 `cryoxplorer-final` 的 `docs/images/workbench-slurm-live-zh.png`。下列图片均为 MATCSG 1.0.0 界面示例。[单账户示例](../images/workbench-slurm-live-zh.png)使用匿名账户 `project`，其余 Slurm 截图使用两个示例账户来展示联动。截图没有查询真实集群或提交作业。

MatterGen 和 CrystalFlow 的文件清单图展示新版客户端连接旧版 Agent 时的兼容表单。当前配套计算端使用[项目目录自动识别](../generator-installation.zh-CN.md)。

| 页面 | 查看截图 |
|---|---|
| Slurm | [公共配置](../images/workbench-slurm-defaults-zh.png) · [计算节点检查](../images/workbench-slurm-check-zh.png) · [新建实验](../images/workbench-slurm-experiment-zh.png) · [英文深色窄屏](../images/workbench-slurm-mobile-en.png) |
| 结构生成器 | [TCSP](../images/workbench-tcsp-files-zh.png) · [可选路径](../images/workbench-tcsp-overrides-zh.png) · [MatterGen](../images/workbench-mattergen-files-zh.png) · [CrystalFlow](../images/workbench-crystalflow-files-zh.png) |
| 安装助手 | [联网安装](../images/workbench-install-hints-zh.png) · [离线准备](../images/workbench-install-offline-zh.png) · [英文窄屏](../images/workbench-install-narrow-en.png) |

## 接口与行为

- `GET /api/v1/environments/{eid}/slurm-resources` 需要已连接的计算端声明 `slurm_resources`。`?refresh=true` 绕过 300 秒缓存。Agent 只接收空数据对象，用固定命令参数查询当前登录身份。`sinfo`、`scontrol`、`sacctmgr` 每条命令限时 3 秒。失败项返回警告，仍展示已知部分。旧计算端保留手动入口。
- 公共配置、SSH 向导、任务检查和新建实验使用同一选择组件。普通 GPU 作业可不限型号，自动计算每个数组任务要求一张指定型号的卡。未能判断唯一推荐分区时需要用户选择。高级手动输入可保留集群自定义的多项 GRES。CPU 表单拦截 GPU 申请。
- `POST /environments/{eid}/defaults` 在 API v1 下保存 `slurm` 和 `gpu_slurm`。首次拆分旧默认值时，只更新用户修改的类型。`recent_slurm` 按环境和设备保存分区、账户及 GRES。内存、CPU 和时限仍来自相应默认设置或当前实验。保留填写中的参数、草稿和复制实验。
- `POST /environments/{eid}/probe` 仍需要显式确认。客户端收到作业号，并核对所申请的显卡数量、必需检查和共享存储后才记忆节点选择。正式创建使用返回的 Slurm 作业编号，只有预检或未获调度器接受时不更新。实验切换分区、账户、GPU、任务或路径会清除过期的检查结果，迟到的回复不能重新标记已修改的表单。
- 实验提交沿用 `partition`、`account`、`gres`，检查时只传这三项调度选项。单样本试算按钮打开预填实验。软件检查、计算节点检查和正式提交分别说明资源消耗。
- 生成器、弛豫模型和安装表单区分目录、文件和仅供核对的内部结构。帮助示例使用 `~/`，不会把绝对路径回填成示例。已有配置、实际输入和系统返回的路径保留原值。默认 TCSP 模板按当前用户主目录解析，标准文件结构在临时目录下核验。环境依赖清单支持自定义文件名。

## 自动化检查

Linux x86-64，Python 3.12.9，Node.js 24.22.3，npm 11.19.1。所有 Python、测试和静态工具均先激活项目环境。Playwright 使用 Chromium 和单个测试进程，测试数据与日常客户端隔离。常规测试屏蔽实际调度命令，SSH 回归使用临时密钥和本机回环的独立服务。

| 检查 | 通过 | 跳过 | 失败 | 范围 |
|---|---:|---:|---:|---|
| 计算端单元测试 | 862 | 0 | 0 | `tests/unit` |
| 计算端集成测试 | 3 | 8 | 0 | `tests/integration` |
| 客户端 Python 测试 | 162 | 1 | 0 | `client/tests` |
| 前端单元测试 | 33 | 0 | 0 | 资源推荐、历史优先、手动 GRES、参数、文件路径 |
| Playwright，构建后的前端和源码客户端 | 67 | 6 | 0 | 连接、表单、导出、实验管理和分析 |
| Playwright，解压后的 Linux 客户端及配套计算端 | 67 | 6 | 0 | 完整浏览器回归，包含七项新增 Slurm 场景 |
| Linux 包补测 | 1 | 0 | 0 | 临时模型登记及模拟计算节点，CUDA 运行库提示随资源变化清除 |
| 合并副本 Python 定向回归 | 64 | 1 | 0 | 客户端 API、资源解析、隔离 SSH、打包、TCSP 示例 |
| 合并副本 Playwright | 42 | 0 | 0 | 资源、生成器、配置、实验表单和并行新增的生成模式 |

各行有重复用例，不能相加为独立用例数量。本轮 pytest 合计 1027 项通过、9 项跳过、0 项失败。pytest-cov 仅统计 `cryoxplorer.agent` 与 `cryox_client`，共覆盖 5791 / 6618 条语句（87.50%）。新查询模块 `slurm_resources.py` 覆盖 111 / 111 条语句。

Python 的 9 项跳过包括需要显式启用的原生工作流、真实 CPU 结构生成、AP 与模型弛豫、TCSP 基线与推理以及 Windows 图形接口。完整浏览器测试跳过 5 个需要特定历史数据或环境的场景，以及一个正式 Si 实验。历史场景中的 CUDA 提示另用私有临时夹具补测通过。未启用真实计算、真实 GPU 验证和正式实验提交。

## 静态检查与风险

| 检查 | 结果 |
|---|---|
| Ruff 0.17.6、Pyright 1.1.414 | 隔离发行基线 13 份 Python 文件的检查、格式和类型均通过。项目 `pyright` 也为 0 错误、0 警告。合并副本的定向 Ruff 检查和 Pyright 通过。 |
| Bandit 1.9.4 | 全部受影响的生产 Python 文件有 0 项高危、0 项中危、8 项低危。原有 6 项，本次新增 B404 与 B603 各 1 项，均位于只读查询模块。逐项核对了命令列表、超时、身份来源和错误处理，没有采用 shell 拼接或接收用户命令。 |
| pip-audit 和 npm audit | 3 份锁定清单分别检查 19、15、8 项，均无已知漏洞报告，未跳过条目。前端锁文件报告 0 项。无新增第三方依赖。 |
| 前端检查与构建 | `npm run check`、`npm test`、`npm run build` 通过。构建仍提示既有 3Dmol 依赖使用 eval 和压缩后部分资源超过 750 kB。 |
| SonarQube | 当前环境没有 `sonar-scanner`，未运行。 |

未发现阻断本次交付的高危或中危问题。合并初期曾检测到与并行任务相关的 3 处既有格式差异。共享工作树最后一次定向格式检查通过。 测试还报告 Starlette 的 HTTP 客户端弃用提示及材料库对测试数据的提示。真实账户权限、即时可用资源和 GPU 驱动仍需在目标集群确认。Windows 两种包未签名，已检查归档和入口，未在原生 Windows 上启动 WebView2 或校验交互登录。

## 构建与兼容性

- 发行文件位于 `dist/workbench-0.1.9/`。使用任务开始时包含原有未提交修改的隔离快照，不把后台任务中途添加的生成器功能混进本次试用包。将本次变更三方合入工作树时保留了后台任务的模型选择、参数和接口。15 个共改文件中，需要手工合并的是 `installation.ts` 的模型选择与路径示例。工作树与独立发行基线分别验证。
- 用现有锁定构建依赖，在独立目录生成 Windows 桌面版、Windows 浏览器版、Linux 版及三个 wheel。未更新已安装的客户端或服务器程序，未修改现有实验目录。Windows 桌面包包含 `Linux-Core` 子目录，版本和哈希与单独发布的两份计算端 wheel 一致。使用已校验的嵌入式 Windows Python 运行时。构建机缺少匹配的 Python 3.14，桌面应用随包提供源码，未生成可选的预编译缓存。
- 检查了两份 ZIP 的 CRC、x64 可执行文件头、桌面和 SSH 入口、Linux 归档所有者字段、3 个 wheel 的内容、所有 3 套客户端内的 47 个本地文档链接和 11 张本次截图。全部软件包检查未发现构建者用户名或个人主目录。另附只读实机截图。候选和配置保留测试覆盖 Linux 新装及 `0.1.8 → 0.1.9 → 0.1.8`，5 项演示实验和保存的模板均可读取。
- 旧计算端不提供列表时可继续手动配置。新版计算端请用独立环境，保留旧作业正在使用的路径和依赖，准备好后再让新连接选用新版。

## 执行记录

以下列出本次执行的主要命令。`$BASE` 表示隔离目录，`$stage` 表示独立打包目录，`$win` 表示已有且按锁文件校验的 Windows 运行时和依赖目录。临时测试目录、鉴权信息及个人路径未写入本文。

```bash
source ~/.Structure-search/bin/activate
ruff check $(cat "$BASE/pyfiles")
ruff format --check $(cat "$BASE/pyfiles")
pyright $(cat "$BASE/pyfiles")
pyright
bandit -q -f json -o "$BASE/logs/bandit-final.json" $(cat "$BASE/prod")
bandit -q -ll $(cat "$BASE/prod")
CRYOX_PRIVATE_SSH=1 python -m pytest -p pytest_cov.plugin --cov=cryoxplorer.agent --cov=cryox_client --cov-report=term-missing --cov-report=json:"$BASE/logs/py4-coverage.json" --tb=short -q -rs -vv --durations=10 tests/unit tests/integration client/tests
for lock in client/locks/*.txt
do
    pip-audit --no-deps --disable-pip --timeout 6 -r "$lock" -f json
done
npm --prefix frontend audit --package-lock-only --ignore-scripts --json
npm --prefix frontend run check
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run e2e -- --workers=1 --reporter=list
npm --prefix frontend run e2e -- history.spec.ts --grep 'Symmetrix CUDA warning' --workers=1
python -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir "$stage/dist" "$stage/core" "$stage/client" "$stage/core/external/generators"
"$stage/env/bin/python" scripts/bundle_workbench.py linux --dist "$stage/dist"
"$stage/env/bin/python" scripts/bundle_workbench.py windows --dist "$stage/dist" --runtime "$win/runtime.zip" --wheelhouse "$win/wheels"
"$stage/env/bin/python" scripts/bundle_workbench.py windows-desktop --dist "$stage/dist" --runtime "$win/runtime.zip" --wheelhouse "$win/wheels" --desktop-packages "$win/desktop"
python scripts/verify_workbench.py "$stage/unpack/CryoXplorer-0.1.9-linux-x86_64"
python scripts/verify_workbench.py "$stage/unpack/CryoXplorer-0.1.9-linux-x86_64" --previous "$stage/unpack/CryoXplorer-0.1.8-linux-x86_64"
(cd "$stage/dist" && sha256sum --check SHA256SUMS)
```

较早的回归尝试中有一次外部终止，退出码 143。随后完整重跑通过。修复前的回归用例复现了旧默认值重置另一类设备记忆的问题，修复后四种组合全部通过。并行开发期间曾短暂出现方法数量与测试断言不一致，单独在合并前副本同样复现。使用更新后的共享快照重测，前端单元和界面定向回归均通过。

## 文件与接口复核范围

以下分组列出本次更新或新增的文件。复核涉及计算端能力、Agent 请求分发、用户配置持久化、API 输入校验、各资源选择入口、节点结果有效性、提交与预检、安装指引和打包交付。

- 计算端与算法示例（`src/cryoxplorer/`）　`agent/resources.py`、`agent/service.py`、`agent/slurm_resources.py`、`config/README.md`、`config/tcsp.yaml`
- 客户端（`client/src/cryox_client/`）　`api/__init__.py`、`api/models.py`、`settings.py`、`workbench.py`
- 前端组件（`frontend/src/components/`）　`EnvironmentChecks.vue`、`ExecutionDefaults.vue`、`GeneratorSetupActions.vue`、`InstallationWalkthrough.vue`、`RegistrationDialog.vue`、`ResourceSummary.vue`、`SetupField.vue`、`SlurmSelector.vue`、`StorageLocations.vue`、`installation.ts`、`resourcePlan.ts`、`setupGuides.ts`、`setupIssues.ts`、`slurm.ts`
- 状态与视图（`frontend/src/`）　`api/types.ts`、`locales/index.ts`、`stores/setup.ts`、`stores/slurm.ts`、`stores/workspace.ts`、`styles/setup.css`、`views/Environments.vue`、`views/NewExperiment.vue`
- 桌面入口与离线发行（`desktop/`）　`README-Windows.txt`、`README.md`
- 打包脚本（`scripts/`）　`bundle_workbench.py`
- 客户端测试（`client/tests/`）　`test_api.py`、`test_desktop_bundle.py`
- 前端测试（`frontend/tests/`）　`history.spec.ts`、`installation.test.ts`、`resourcePlan.spec.ts`、`resources.spec.ts`、`setup.spec.ts`、`slurm.spec.ts`、`slurm.test.ts`
- 计算端测试（`tests/`）　`integration/test_agent_ssh.py`、`integration/test_tcsp_workflow.py`、`unit/test_slurm_resources.py`
- 界面截图（`docs/images/`）　`workbench-crystalflow-files-zh.png`、`workbench-install-hints-zh.png`、`workbench-install-narrow-en.png`、`workbench-install-offline-zh.png`、`workbench-mattergen-files-zh.png`、`workbench-slurm-check-zh.png`、`workbench-slurm-defaults-zh.png`、`workbench-slurm-experiment-zh.png`、`workbench-slurm-live-zh.png`、`workbench-slurm-mobile-en.png`、`workbench-tcsp-files-zh.png`、`workbench-tcsp-overrides-zh.png`
- 说明与记录（`docs/`）　`automatic-computing.md`、`automatic-computing.zh-CN.md`、`design/architecture-evolution.md`、`installation.md`、`installation.zh-CN.md`、`troubleshooting-fixes.md`、`workbench-maintenance.zh-CN.md`、`workbench-slurm-validation.zh-CN.md`、`workbench-validation.zh-CN.md`、`workbench.md`、`workbench.zh-CN.md`
- 版本与入口（仓库根目录）　`CHANGELOG.md`、`README.md`、`README.zh-CN.md`、`client/pyproject.toml`、`frontend/package-lock.json`、`frontend/package.json`、`pyproject.toml`
