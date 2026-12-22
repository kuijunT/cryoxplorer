# 工作台试用版验证记录

> 历史科研与验证记录。下列版本、路径和实测结果来自 CryoXplorer，不代表 MATCSG 的验收结果。
>
> 文中链接的工作台图片已更新为 MATCSG 1.0.0 演示界面。复查当时的界面请查看 Git 标签 `cryoxplorer-final` 下的同名图片。

[中文教程](../workbench.zh-CN.md) · [English](../workbench.md) · [开发与维护](../maintenance/workbench.zh-CN.md) · [版本记录](../../CHANGELOG.md)

各节记录当时实际验证的版本和平台。新版功能请查阅[更新记录](../../CHANGELOG.md)，旧版测试结论仅适用于对应构建。

## 2026-12-21 · 工作台 0.1.10 和计算端 0.2.0+workbench.8

配套外部适配器 `0.1.0+workbench.3`。详见[生成参数、模型和批量示例](../generation-controls.zh-CN.md)及[真实生成结果与测试边界](generator.zh-CN.md)。

## 2026-12-20 · 工作台 0.1.9 和计算端 0.2.0+workbench.7

本版支持 Slurm 资源选择、按 CPU 和 GPU 分开记忆、计算节点检查反馈和配置路径核对。见[使用说明](../workbench.zh-CN.md#选择-slurm-资源)及[验证记录与交付清单](workbench-slurm.zh-CN.md)。

## 2026-12-20 · 工作台 0.1.8 和计算端 0.2.0+workbench.6

本次把资源核对、生成器安装、路径填写和七种模式的参数界面合入同一套试用包。Linux 计算端随附扩展的 AIRSS 能力说明。协议仍为 1，外部适配器仍为 `0.1.0+workbench.2`。当前交付目录为 `dist/workbench-0.1.8/`，安装包和本次专用的校验清单不进 Git。

| 检查 | 通过 | 跳过 | 失败 | 覆盖范围 |
|---|---:|---:|---:|---|
| 计算端 pytest | 859 | 5 | 0 | 语句覆盖率 83%，包含隔离的本地 SSH 与 PyXtal CPU 生成 |
| 客户端 pytest | 154 | 1 | 0 | 语句覆盖率 91%，含 9 项打包测试 |
| 前端单元测试 | 30 | 0 | 0 | 参数、模板、历史兼容与资源估算 |
| Playwright | 60 | 6 | 0 | Linux 打包程序和 Chromium，中英文、深浅主题、七种模式、窄屏、安装流程、文件和资源核对 |

- 三份 wheel 在临时目录安装并导入。新计算端返回 5 种生成器、7 种模式、13 个 AIRSS 指令和元素对规则。默认模板未写死 `MINSEP` 或 `VARVOL`。
- 10 万条模拟记录按 100 个体系建立索引。使用 1 个 Playwright 测试进程时，模拟、索引及界面更新共 20.916 秒，十次体系切换为 65–70 毫秒，翻页 67 毫秒，筛选 19 毫秒。此处只测模拟数据上的界面操作。
- Linux 版完成新安装及 0.1.7 → 0.1.8 → 0.1.7 的升级回退测试，偏好、模板、5 个演示实验和候选缓存可继续读取。修复了离线更新记录链接指向仓库目录的问题，重新打包后复测通过。
- 核对两份 Windows ZIP 的 CRC、x64 启动文件、桌面入口、SSH 助手、依赖、离线教程和网页资源。Windows 桌面 ZIP 另含 Linux 计算端、外部适配器及 15 张本版界面截图。6 份软件包的 SHA-256 校验通过。
- Windows 桌面包未签名，未在原生 Windows 上验证启动、WebView2 和 SSH 交互登录。跳过的检查包括 Win32 图形接口、实际 AP 弛豫、TCSP 模型及基线和需私有数据的浏览器场景。未提交 Slurm 作业或执行真实 GPU 搜索。

## 2026-12-20 · 工作台 0.1.7 和计算端 0.2.0+workbench.5

本次验证覆盖实验管理、分组目录与回收站。永久删除仅使用临时创建的测试实验。历史目录只读校验。

### 零外压与晶胞自由度

2026-12-20 在本机 Linux 单核 CPU 上核对了[计算端环境](../installation.zh-CN.md#airsspy-与零压弛豫)。从上游默认分支的固定提交导出独立源码副本，核对 `ml_runners.py` 和 `cmd_run.py` 的 Git 对象。按进程选择源码副本或原安装包，检查实际导入路径和 `ap run search/relax` 的帮助。未替换已安装的软件。

| AIRSSpy 来源 | 标识 | `airsspy/jf/ml_runners.py` 的 SHA-256 |
|---|---|---|
| 计算环境本地补丁版 | 0.1.4 | `51adbdbbdc5f702081974e54dec4af63789116bf6dae4dbee23952483d4f8fdf` |
| [上游 develop](https://github.com/zhubonan/airsspy/blob/a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90/src/airsspy/jf/ml_runners.py#L512-L521) | 0.1.4，提交 `a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90` | `90783be80b5e9f32c921ca46eb4f4c894fb646531d03b62fd1178b5c05ed0cc1` |

另核对了 [PyPI 0.1.3](https://pypi.org/project/airsspy/0.1.3/#files) 的 wheel 摘要和文件清单。它没有 `ap` 入口，也不含上述模块，未纳入弛豫对照。[上游命令行](https://github.com/zhubonan/airsspy/blob/a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90/src/airsspy/cli/cmd_run.py#L975-L1000)的 `--eddp-fixed-cell` 属于 EDDP，不能切换 Symmetrix 的晶胞自由度。

用2026-12-17 性能测试固定候选库的首个 16 原子 Si 结构重放。两版均使用同一份 MACE-128-L1 模型、Symmetrix CPU、FIRE、`fmax=0.1 eV/Å`、最多 200 步并保留轨迹。CryoXplorer 显式传入 `--pressure`，默认值 0.001 GPa。直接使用 `ap run relax` 时，该选项在这两版的默认值均为 0。

| 两个构建各运行一次 | 优化步数 | 初始体积 (Å³) | 最终体积 (Å³) | 最终平均内压 (GPa) | 轨迹检查 |
|---|---:|---:|---:|---:|---|
| 0 GPa | 12 | 317.4252 | 317.4252 | 1.7716 | 每帧晶格矩阵与初始值完全一致，原子位置改变 |
| 0.001 GPa | 53 | 317.4252 | 324.5573 | 0.0235 | 原子位置、晶格长度和夹角均改变 |

4 次运行均产生经校验的 `CONVERGED` 记录。内压按 ASE 应力张量的 `−tr(σ)/3` 换算为 GPa。只有启用变胞时，外压才参与晶胞优化。两个构建在相同外压下逐帧比较，晶格和位置（Å）、能量（eV）、力（eV/Å）及应力（eV/Å³）各分量的绝对差均不超过各自单位下的 `1e-10`。单个样本用于检查优化自由度，不能据此推断其他体系的平衡压力。此次未实测 GPU、ASE/MACE 或 torch_sim。

**环境核对。** 本机有 `symmetrix 0.0.1` 和 `symmetrix-xl 0.1.1` 两份发行包元数据。实际导入模块的版本为 0.1.1，计算器、模型转换和 JIT 文件均与 `symmetrix-xl` 的安装清单一致。计算环境的 `python -m pip check` 还发现旧 `cryox-client 0.1.1` 缺少 FastAPI、Uvicorn，且 AnyIO、idna 版本偏低。加入已有的客户端测试依赖后检查通过。两次检查均未修改已安装的包。工作台和计算端建议使用独立环境。

## 2026-12-20 · Windows 桌面试用版 0.1.6

Linux 私有 OpenSSH、界面回归和打包检查已执行。Windows 实机窗口和图形认证联动待验。

## 2026-12-18 · 工作台 0.1.5 与计算端 0.2.0+workbench.4

本版覆盖四步新建实验、七种生成方法、星标偏好、模板差异预览及科学参数扩展。详见[操作说明](../workbench.zh-CN.md#选择结构生成方法)和[计算端字段表](../maintenance/workbench.zh-CN.md#结构生成草稿与模板)。下方早期版本的原生运行记录仅说明当时验证过的构建。

## 2026-12-17 · 工作台 0.1.4 与计算端 0.2.0+workbench.3

[实验文件操作](../workbench.zh-CN.md#在哪里找实验和文件) · [English](../workbench.md#find-an-experiment-and-its-files) · [存储接口和恢复](../maintenance/workbench.zh-CN.md#实验位置与文件访问)

### 实验位置与文件管理

试用包基于 `b41ce00e15` 和本次存储功能的文件构建。保留 API v1、Agent 协议 1 和既有依赖。构建使用独立源目录，排除了工作区同时进行的桌面启动器修改。所有真实计算、SSH 通道和浏览器测试都用单独的测试目录。

| 实测 | 结果 |
|---|---|
| 默认和自选路径 | 中文与空格、同名实验、切换环境、复制实验、只读历史登记和清空本机登记后恢复均通过。预检不建实验目录。复现了索引盘写满会留下空目录的问题，修复后原请求可重试。已验证拒绝父目录替换、未授权目录、越界、软硬链接、管道和其他运行的弛豫目录。 |
| SSH 和浏览器 | 使用专用临时密钥、私有已知主机文件和 `sshd -i`，未使用外部账户。安装包经 OpenSSH 恢复实际 Slurm 实验，预览原文和三维结构，下载的 CELL 与原件 SHA-256 相同。未测试外部站点的密码或动态验证码。 |
| Slurm 与资源记录 | 自选目录下的 Si 纯生成作业 `648999_0` 按请求停止，原位续跑 `649000_0` 完成，重复提交与重复续跑没有新增作业。可读取资源、日志和结构。共享目录检查 `649003` 在 cn02 通过，临时标记已清除。 |
| 跨节点 | 同一 NFS 目录在登录节点与 cn02 的设备号不同。修正前会误报换盘。改用导出来源与 inode 后，作业 `649002` 在 cn02 读到登录节点登记的同一文件，摘要一致。反向也能从登录节点恢复 cn02 创建的实验并读取 RES。共享盘应使用一致的导出源名和绝对路径。 |
| 真实计算 | 通过 Linux 安装包在 cn02 的独立分配 `649001` 和最终复测 `649012` 中直接运行 Si 单次 AIRSS、Symmetrix 和 MACE。两次都收敛，刷新后可查看资源和双结构。原生 AP、PyXtal 和 TCSP 的 8 个可选集成用例在作业 `648996` 全部通过。 |
| 分页与传输 | 临时目录内生成 10 万个空 CELL 文件，首段、中段和末段共取 4 页，每页 100 项，单次约 0.04–0.16 秒。该测量不含 SSH、浏览器渲染和结构解析。浏览器流式保存测试使用模拟文件选择器和真实 32 MiB 加 123 字节的稀疏文件。另验证了 12 种文本扩展名、CIF 几何、空文件、二进制轨迹及传输期间文件变更。 |
| 旧版兼容 | 新客户端通过 `workbench.2` 计算端提交旧布局实验，指定自选路径时被拒绝。换到 `workbench.3` 后，原本机缓存和新缓存均能找回实验，预览和读取三维结构。原 CELL 和 JSON 文件逐字节不变。0.1.3 客户端也可从新计算端查询旧实验。 |

### 校验结果与边界

- 工作台使用 Linux x86-64、Python 3.12.9 和 Node 24.22.3。Ruff 代码检查和格式检查通过，发行源目录共检查 166 个 Python 文件。Pyright 默认平台和 Windows 目标均为 0 错误、0 警告。Bandit 扩展到 Slurm 和工作循环后报告高危 0、中危 0、低危 28，涉及既有子进程导入及调用。复核了固定 `srun` 参数与标准输入传参。SonarQube 扫描器在本机不可用。
- 计算端专项回归 56 项通过，包含 14 项存储专项和两条真实的私有 SSH 通道。登录节点的一次完整回归收到 SIGTERM，改在 cn02 分配 `649004` 中打开所有原生计算和 SSH 开关重跑，693 项通过、0 失败、0 跳过，覆盖率 84%。两条警告分别涉及 CIF 分数坐标舍入与 TCSP 替换元素不匹配用例。
- 客户端发行源目录 77 项通过、0 失败、0 跳过，覆盖率 94%。含并行开发改动的工作区另跑 95 项通过、0 失败、1 项 Win32 原生测试在 Linux 跳过。两轮都出现上游 Starlette 测试客户端的弃用提示。
- 前端类型检查、生产构建和 6 个单元测试通过。Linux 安装包的 Chromium 回归 17 项通过，1 项真实计算单独执行并通过。覆盖中英文、浅深色、390 像素窄屏、剪贴板、表单、文件和分析等操作。10 万条模拟记录的体系切换为 231–258 毫秒，翻页 217 毫秒，筛选 49 毫秒。构建保留上游 3Dmol 的直接 eval 提示，未放宽内容安全策略。
- `npm audit` 和三份客户端锁文件审计均未检出已知漏洞。计算端直接依赖及可选依赖审计在现有 `torch 2.9.1` 检出 5 条公告，编号为 `PYSEC-2026-139`、`PYSEC-2025-194`、`PYSEC-2025-195`、`PYSEC-2026-2286`、`PYSEC-2026-1856`。本次未更换科研依赖。不要在受信任环境里加载来源不明的模型。
- Linux 0.1.3 → 0.1.4 → 0.1.3 升级与回滚保留一个模板和五个实验。复用构建目录时，打包脚本拦截了含旧前端文件的 wheel。在干净目录中重建后，三个客户端包逐一比对 22 份前端文件，三个 wheel 与三个归档的 SHA-256 均通过。两份 Windows 包核对了 ZIP、x64 启动程序、内置 Python 和源码。Windows 桌面包未签名，仍需 Windows 实机核对 WebView2 窗口、文件保存对话框及桌面启动。

### 复核入口与命令

- 计算端检查了 `src/cryoxplorer/agent/{storage,files,service,resources,probe}.py`、`tests/unit/test_agent_storage.py` 和 `tests/integration/test_agent_ssh.py`，追踪了 `planning`、`manager`、`monitor`、`artifacts`、`workflow/request`、`store/manifest` 和 Slurm 提交调用。
- 客户端检查了 `client/src/cryox_client/api/{__init__,models,download}.py`、`workbench.py` 和 `client/tests/test_api.py`，追踪了连接、登记、缓存和浏览器鉴权。新增路由只使用计算环境或实验 ID、文件分区及相对路径。保存位置独立于模板和科研参数。
- 前端检查了 `frontend/src/api/{index,types}.ts`、`components/{StorageLocations,StoragePicker,ExperimentFiles,FileBrowser,Icon}.vue`、`views/{Environments,NewExperiment,Experiments}.vue`、`main.ts`、`locales/index.ts`、`styles/files.css` 和 `frontend/tests/{session,storage.spec}.ts`。同时核对两份 pyproject、前端包版本与锁文件、中英文教程、维护手册、Windows 说明和更新记录。

下列命令在项目环境中运行，构建和测试依赖使用预先准备的独立目录。`core-deps.txt` 为按本机已安装版本锁定的计算端直接依赖及可选依赖清单，`current` 与 `previous` 分别指向两版已解压客户端。浏览器用例按[维护手册](../maintenance/workbench.zh-CN.md)配置私有历史样本和测试工作区。带原生计算开关的用例在已分配的计算节点运行。

打包命令节选中，`base` 指工作区，`stage` 是独立源码目录，`pack` 是临时构建环境，`tmp` 指 `dist/cryox-storage-0.1.4/` 的绝对路径。使用已有离线依赖和新装的工作台 wheel 运行打包脚本。常规构建可按维护手册使用 `scripts/build_workbench.sh`，该脚本每次自行创建独立构建目录。

```bash
source ~/.Structure-search/bin/activate
scripts=(scripts/{benchmark_workbench,bundle_workbench,client_entry,prepare_torchsim_ap,verify_workbench}.py)
files=(src tests/unit tests/integration client/src client/tests desktop "${scripts[@]}")
ruff check "${files[@]}"
ruff format --check "${files[@]}"
pyright src client/src desktop "${scripts[@]}"
pyright --pythonplatform Windows client/src desktop
bandit -r src/cryoxplorer/{agent,slurm,workflow/loop.py} client/src desktop "${scripts[@]}" -ll
CRYOX_PRIVATE_SSH=1 python -m pytest -q tests/unit/test_agent*.py tests/integration/test_agent_ssh.py --tb=short -rs
python -m pytest -q client/tests --tb=short -rs --cov=cryox_client
export CRYOX_PRIVATE_SSH=1 CRYOX_RUN_AP_INTEGRATION=1 CRYOX_RUN_PYXTAL_INTEGRATION=1
export CRYOX_RUN_TCSP_EXPORT_INTEGRATION=1 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=1
python -m pytest -q tests/unit tests/integration --tb=short -rs --cov=cryoxplorer --durations=12
npm --prefix frontend run check
npm --prefix frontend run build
npm --prefix frontend test
CRYOX_STORAGE_GUI=1 CRYOX_UI_SCALE=1 npm --prefix frontend run e2e
CRYOX_REAL_GUI=1 npm --prefix frontend run e2e -- tests/real.spec.ts
npm --prefix frontend audit --audit-level=high
for lock in client/locks/*.txt; do pip-audit --disable-pip --no-deps -r "$lock"; done
pip-audit --disable-pip --no-deps -r .local-build/paths/core-deps.txt
python -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir "$tmp" "$stage" "$stage/client" "$stage/external/generators"
"$pack/env/bin/python" scripts/bundle_workbench.py linux --dist "$tmp"
"$pack/env/bin/python" scripts/bundle_workbench.py windows --dist "$tmp" --runtime "$base/.local-build/win/runtime.zip" --wheelhouse "$base/.local-build/win/wheels"
"$pack/env/bin/python" scripts/bundle_workbench.py windows-desktop --dist "$tmp" --runtime "$base/.local-build/win/runtime.zip" --wheelhouse "$base/.local-build/win/wheels" --desktop-packages "$base/.local-build/win/desktop"
python scripts/verify_workbench.py "$current" --previous "$previous"
(cd dist/cryox-storage-0.1.4 && sha256sum --check SHA256SUMS)
git diff --check
```

## 2026-12-17 · 工作台 0.1.3 与计算端 0.2.0+workbench.2

[资源监控示例](../images/workbench-resources-zh.png) · [英文界面](../images/workbench-resources-en.png) · [Windows 启动说明](../../desktop/README.md)

复核了 `src/cryoxplorer/agent/` 的节点发现、采集、身份与记账，`workflow/loop.py` 的体系锁与采集器生命周期，`slurm/{scheduler,status}.py` 的数组状态，`client/src/cryox_client/` 的连接、配置、API、SQLite、统计与导出，以及 `frontend/src/` 的启动、向导、环境、实验和曲线页面。另检查了桌面启动脚本、打包、版本、相关测试、文档和 Git 差异。API 仍为 `/api/v1`，Agent 协议仍为 1。新增功能由 `check.features` 声明，未引入新的运行时依赖。

### 检查与实测

Linux x86-64，Python 3.12.9。项目命令在同一终端先运行 `source ~/.Structure-search/bin/activate`。客户端依赖、Chromium、Windows 运行时和包均来自已准备的独立构建目录。详细命令见[开发与维护](../maintenance/workbench.zh-CN.md)。

| 检查 | 结果与范围 |
|---|---|
| `ruff check`、`ruff format --check` | 计算包、单元和集成测试、客户端与测试、桌面及相关脚本共 162 个文件通过 |
| `pyright src client/src desktop scripts/*workbench*.py scripts/client_entry.py scripts/prepare_torchsim_ap.py`、`pyright --pythonplatform Windows client/src desktop` | 两次均 0 错误、0 警告 |
| `bandit -r` 及 `bandit -r … -ll -q` | Agent、调度、工作循环、客户端、桌面和脚本未见中高风险，扫描错误 0。低风险 28 项，B404 共 13 项、B603 共 14 项、B606 共 1 项。复核了外部程序入口、参数来源、权限和固定的 `execv` 调用 |
| `CRYOX_PRIVATE_SSH=1 python -m pytest tests/unit tests/integration -p no:cacheprovider -q -rs --tb=short --cov=cryoxplorer --cov-report=term` | 最终源码在 cn05 的独立分配 `648567` 上 671 通过，0 失败，8 跳过，覆盖率 84%。两条既有警告来自 pymatgen 的 CIF 坐标舍入及 TCSP 元素替换。默认跳过的 8 项另行执行，见下文。独立运行的 SSH 和其他子进程未纳入主进程行覆盖率 |
| `python -m pytest client/tests -q --cov=cryox_client --cov-report=term` | 75 通过，0 失败，0 跳过，覆盖率 93%。Starlette 的测试客户端有 1 条既有弃用提示 |
| `CRYOX_PRIVATE_SSH=1 python -m pytest tests/integration/test_agent_ssh.py -q` | 2 通过，覆盖临时密钥、首次指纹确认、已知密钥变化、端口、发现、旧入口与断连后恢复。测试仅使用私有 `sshd -i` 管道，未开放网络端口 |
| `npm --prefix frontend run build`、`npm --prefix frontend test` | Vue 类型检查、静态资源、许可清单与探测脚本构建通过。6 项单元测试通过，0 失败，0 跳过。3Dmol 自带的可选字符串回调仍有直接 `eval` 构建提示，界面内容安全策略继续禁用动态求值 |
| `CRYOX_UI_SCALE=1 npm run e2e` | 在解包的 Linux 客户端上启用历史记录、GPU 配置与规模用例，Playwright Chromium 16 通过，0 失败，1 项真实计算单独运行。覆盖中英文、深浅色、首次启动、SSH 分步操作、暂停、范围、CSV、日志、结构和分析 |
| `npm --prefix frontend audit --audit-level=high`、对每份 `client/locks/*.txt` 执行 `pip-audit --disable-pip --no-deps -r` | 前端和三份客户端清单均未报告已知漏洞。另检查本机已安装的计算依赖，原有 torch 2.9.1 报告 PYSEC-2026-139、PYSEC-2025-194、PYSEC-2025-195、PYSEC-2026-2286、PYSEC-2026-1856。保留现有科学环境，建议在独立环境评估修补版本并回归模型结果 |

### 真实计算和恢复

- **交互认证**。用独立伪终端启动解包后的 Linux 客户端，通过私有 `sshd -i` 验证临时服务器指纹。系统 OpenSSH 在该终端询问临时加密私钥的解锁口令，登录后返回节点信息。检查本次 API 回包和客户端数据目录，未找到测试口令、私钥、临时密钥路径或会话凭据。此项只验证密钥解锁流程。另用 `ast.parse` 的 Python 3.8 语法模式检查了探测程序，实际运行的是 Python 3.12.9。
- **Linux 实验界面**。在独立 Slurm 分配内用 `CRYOX_REAL_GUI=1 CRYOX_REAL_CUDA=0 npm run e2e -- tests/real.spec.ts` 操作解包客户端，走 Linux 直接执行的完整路径。AIRSS + Symmetrix/MACE 的三个独立 Si 搜索 `648555`、`648566` 和 `648589.0` 均收敛，前两次各 1 项通过。最后一次本地 `srun` 进程提前返回 143，远端测试步骤继续运行。通过 Playwright 的 `.last-run.json` 和 `sacct` 分别确认该用例通过、作业步骤 `COMPLETED` 且退出码 0。核对无其他步骤后释放仍在计时的空闲父分配，所以父作业显示已取消。重新从空缓存读取末次实验，确认 58 个图表点、285.960 秒用时、191.423 CPU 秒、峰值 RSS 1,755,992,064 字节，CPU 实验的 GPU 指标留空。CSV 和三维结构显示通过。三次候选及焓值 −5.181518、−5.102532、−5.181509 eV/atom 均与安装的 wheel 直接读取结果一致。
- **SSH 与 GPU 回放**。使用解包的 Linux 客户端、临时密钥、独立 SSH 配置和 2222 端口，通过浏览器向导完成探测、手动选择已安装的 wheel、保存和重连。登录节点可见 64 核，探测返回两个环境选项。空缓存恢复后，在资源页核对实际计算节点 `gn02`、作业 `648534_0`、四张曲线、CSV 的 `simulated=False` 和结构对照。两条 Si 都已收敛，第一条焓为 −5.105093 eV/atom，与安装后计算包的 `select_lowest_energy_structures` 一致。
- **Slurm CPU 并行与续跑**。`648531` 的 C 和 Si 各完成一次生成。体系累计 6.992 秒，合并用时 3.543 秒，CPU 实耗 5.340 秒，正式分配合计 16 核秒。`648542` 完成 5 次尝试后停止，`648549` 续跑至 9 次。保留两段历史，合并用时 17.650 秒，CPU 实耗 12.011 秒，排队约 34 秒，暂停约 12.9 秒。
- **排队时取消与重连**。初验发现 `sacct` 会把未启动的数组折叠成类似 `648551_[0%1]` 的标识。改用 `--array` 与 `JobID`，复核原作业为已停止，并以 `648553` 续跑。正式包又用 `648587` 和 `648588` 验证重复提交、停止、续跑、关闭客户端、从空目录恢复及离线报告。共享文件系统短时间看不到进度文件时先等待检查点，此轮从 `UNKNOWN` 正确回到 `DONE`，原始候选只有一条。
- **Slurm GPU**。最初 `648533` 因 CUDA 运行库不匹配失败。显式选择 RTX 4090 并在该次测试的计算环境提供 CUDA 13.2 路径后，`648534` 完成两次弛豫。Worker 区间 23.384 秒、CPU 18.820 秒。`sacct` 报告 23 秒、4 CPU、1 GPU、TotalCPU 19.214 秒。显存采样峰值 738 MiB，有效进程级 GPU 观测 10 秒，期间最忙进程平均 SM 利用率 1.5%。这些读数只覆盖驱动实际返回的时段。
- **同机隔离**。`648539` 在同一分配内同时运行两套独立实验。CPU 任务生成 6 个结构且无 GPU 读数，GPU 任务两个 Si 收敛，显存峰值 738 MiB。仅对测试进程使用 `htop` 和 `nvidia-smi pmon` 交叉观察。单次 AP 快照为 CPU 58.7%、RSS 约 784 MiB，独立驱动查询曾记录 738 和 744 MiB。取样时刻、单进程与整棵进程树的统计范围不同，秒级峰值可能漏采。
- **原有科学集成用例**。在计算节点显式启用 `CRYOX_RUN_AP_INTEGRATION`、`CRYOX_RUN_PYXTAL_INTEGRATION`、`CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION` 和 `CRYOX_RUN_TCSP_EXPORT_INTEGRATION`，运行 `python -m pytest tests/integration/test_{native_workflow,pyxtal_workflow,tcsp_workflow,tcsp_export}.py`。`648552` 在 cn01 上 7 通过，1 项 PyXtal NaCl 到达候选超时。`648554` 同节点复测再次超时。`648557` 在 cn02 使用原有参数单项通过，用时 160.96 秒。未调高时限，也未改变失败候选的判定。

### 性能与统计口径

- **候选缓存**。Slurm `648586` 在 cn01 的 AMD EPYC 9654 节点运行，申请 1 个逻辑核、3 GiB 内存，使用节点本地 ext4 临时目录。`python scripts/benchmark_workbench.py` 写入 100 体系 × 1,000 条模拟候选，索引 4.876 秒，汇总 88 毫秒，SQLite 主文件 41,508,864 字节。100 次分页中位 3.91 毫秒，最慢 4.82 毫秒。这个基准不读真实结构文件。
- **浏览器操作**。`648572` 在 cn05 通过 Linux 交付包和 Chromium 操作 10 万条模拟候选。模拟、建索引及页面更新约 13.07 秒，随后 10 次体系切换 329–369 毫秒，翻页 347 毫秒，焓筛选 31 毫秒。
- **历史曲线**。同一 cn01 分配下运行 `python scripts/benchmark_workbench.py --resource-hours 24`，模拟 100 个体系每 5 秒一次，共 1,728,000 次观测。模拟及写入 17.98 秒，首次合并 38.06 秒。缓存后读取最近 5 分钟 96 毫秒、单体系全程 174 毫秒、实验全程 140 毫秒，每次最多 600 点。SQLite 主文件 157,351,936 字节，进程峰值 RSS 44,536 KiB。首次同步另受 SSH 和远端文件系统速度影响。
- **归档往返**。从交付的两个 wheel 导入采集器、Agent 和客户端，用 8 个并行体系模拟两小时，合计 11,520 个五秒区间，其中 4 个体系包含一秒的 GPU 子样本。分五次读取，跨越 30 分钟的归档边界，每个同步页重复写入两次。最后由空库重建，与增量读取结果逐项相等。验证了 16 核时、480 个绘图点及按同一时刻合计的内存和显存峰值。
- **采集开销**。同一个预热后的 Symmetrix/MACE 计算器反复求 Si 金刚石 2 × 2 × 2 超胞的力，按固定正弦序列偏移第一个原子的 x 坐标。关闭 A、开启 B 按 ABBA BAAB 交替，各四轮，校验相同序列的力累加结果。CPU `648536` 在 cn01 固定单核，每轮 1,346 步、约 38 秒，均值增加 0.80%，中位数增加 0.69%。GPU `648540` 在 gn02 的 EPYC 9354 和 RTX 4090 上每轮 8,053 步、约 26 秒，均值增加 0.010%，中位数增加 0.054%。这两组工作负载低于 2% 目标，不能据此保证短任务或其他机器的耗时。

### 交付、兼容与限制

- **登录节点的重复回归**。新增最后 3 个调度用例前，`CRYOX_PRIVATE_SSH=1 python -m pytest tests/unit tests/integration -q -rs --tb=short --cov=cryoxplorer --cov-report=term` 首轮 668 通过、8 跳过。再次全量运行时 657 通过、11 失败、8 跳过，覆盖率 84%。失败涉及取消前的就绪标志、外部生成器、测试生成器和 TCSP 准备。日志可见准备阶段超时、等待子进程超时及由此缺失的候选字段，不能单凭日志确定系统负载是唯一原因。以同一终端环境、原有时限和参数对这 11 个原始用例 ID 执行 `python -m pytest <用例列表> -v -rf --tb=short --cov=cryoxplorer --cov-report=term`，11 通过、0 失败、0 跳过，用时 76.65 秒。最终源码在独立计算节点的完整回归也全部通过默认启用的用例。
- 复核中发现并修复了 8 个可复现的边界用例。挂起、重新排队及等待释放的 Slurm 作业在记账超时后仍由调度器管理。部分 GPU 进程采样失效时，实时总量留空，单体系保留可信读数。续跑会使用最新的持锁实例，并标记上一次采样中断。分配记录不全时不计算总效率。即便并行任务覆盖同一时段，也会检查每个体系的缺口。长历史同步期间界面先返回同步状态，CSV 等待同步完成。修复前分两次分别复现 6 和 2 项失败，修复后均已通过。
- 用 `python -m pip wheel --no-index --no-deps --no-build-isolation` 构建，并在隔离目录用 `python -m pip install --no-index --no-deps --target` 检查本项目两个 wheel。通过 `scripts/bundle_workbench.py` 的 `linux`、`windows` 和 `windows-desktop` 目标生成试用版。核实源码、浏览器资源、探测脚本和 wheel 中的 RECORD，`sha256sum -c SHA256SUMS` 对新旧共 18 个文件全部通过。
- `python scripts/verify_workbench.py <新版目录> --previous <旧版目录>` 验证 0.1.2 → 0.1.3 → 0.1.2，模板、偏好和 5 个实验均保留。`648571` 在同一私有数据目录交叉启动两版 Linux 客户端和两版 Agent，四种组合均能读取原 Si 结果。新客户端连接旧 Agent 时提示升级，曾经同步的资源可从缓存读取。原始 runs 和 outputs 目录的文件摘要切换前后一致。
- 另检查 342 个页面、宽度及语言组合。没有整页横向溢出，三个原有页面的标题栏在 114 种组合下有 6 px 内部边距偏移，仍在页面留白内。Windows 桌面和浏览器 ZIP 各有 739 和 577 个文件，检查了 CRC、PE 类型、启动器路径、DLL、23 和 16 个包的依赖约束、静态内容与回退脚本。Linux 上用 Chromium 替代渲染器检查了真实桌面 Python 入口、无控制台启动、WebGL、下载和退出。
- Windows 试用包未签名。当前没有 Windows 主机，尚未实测原生 WebView2、双击 EXE、文件对话框和 Windows OpenSSH。私有 SSH 测试没有实际站点的密码与动态验证码服务。额外的 GPU 打包端到端作业预计超出验证窗口，已在排队阶段取消本轮自建的 `648550`，未占用 GPU。GPU 计算与正式包回放分开验证。
- 该集群上的 GPU 开销测试在进程退出时提示 `Kokkos::Cuda::finalize()` 异常。关闭采集器的对照作业 `648541` 也出现相同信息，两次均返回 0。需要在目标计算环境继续排查 CUDA/Kokkos 清理过程。当前没有可用的 SonarQube 扫描器，未触发外部 CI，也未向外部发布。

## 2026-12-17 · 工作台与桌面客户端 0.1.2

[浅色工作台](../images/workbench-zh.png) · [深色工作台](../images/workbench-dark-zh.png) · [English preview](../images/workbench-en.png) · [Windows 启动说明](../../desktop/README.md)

本轮复核了 Vue 页面、导航与搜索、表格、ECharts 和 3Dmol 组件、图标、主题样式、客户端偏好 API、测试、打包脚本和中英文离线教程。与 0.1.1 相比，客户端只在偏好设置里增加可选的 `theme` 字段。旧格式仍然有效。计算内核、Agent、科学参数、排名规则和实验数据格式没有改动，也没有新增依赖。

### 检查与结果

以下项目命令在 Linux x86-64 的项目环境中运行，使用 Python 3.12.9、Node 24.22.3 和已有的隔离客户端依赖目录。每个新终端均先执行 `source ~/.Structure-search/bin/activate`。

| 范围和执行命令 | 本轮结果 |
|---|---|
| `npm --prefix frontend run build`、`npm --prefix frontend test`、`node frontend/icon.mjs` | Vue 类型检查、打包及许可证清单生成通过。6 个前端单元测试通过，0 失败，0 跳过。核对了图标中 16 至 256 像素的 7 个尺寸。保留 3Dmol 内可选回调的直接 eval 构建警告，未放宽内容安全策略 |
| `python -m pytest client/tests -q --cov=cryox_client --cov-report=term-missing` | 50 通过，0 失败，0 跳过。客户端行覆盖率 93%。包括旧格式偏好、主题白名单、错误请求、资源缺失和离线教程配图。Starlette 测试客户端提示现用 httpx 接口将弃用 |
| `npm run e2e -- tests/history.spec.ts tests/scale.spec.ts tests/workbench.spec.ts tests/appearance.spec.ts` | 在 `frontend/` 中指定真实解压后的 Linux 客户端、只读历史数据和 `CRYOX_UI_SCALE=1`。Playwright Chromium 12 通过，0 失败，0 跳过。包括重载主题、更新图表、键盘、长列表、窄屏、实验向导、停止续跑、历史文件、轨迹、筛选与 ZIP 导出 |
| `ruff check`、`ruff format --check`、`pyright`、`pyright --pythonplatform Windows` | Ruff 检查 `desktop`、`client/src/cryox_client`、`client/tests`、`scripts/bundle_workbench.py` 和 `scripts/verify_workbench.py`，20 个文件通过。Pyright 对上述生产源码的 Linux 和 Windows 目标均为 0 错误、0 警告 |
| `bandit -r desktop client/src/cryox_client scripts/{bundle_workbench,verify_workbench}.py` | 0 高危，0 中危，7 个既有低危提示，包括 B404 三处和 B603 四处。涉及 OpenSSH、下载工具和验证进程。调用使用参数列表，界面没有新增 Shell 执行入口 |
| `npm --prefix frontend audit --audit-level=high`、`pip-audit --no-deps --disable-pip -r` 分别检查 `client/locks/` 下三份清单 | 均未报告已知漏洞。Python 范围为清单内固定版本。本轮只同步客户端和前端版本号 |
| `python -m pip wheel`、`python scripts/bundle_workbench.py` 的三个平台目标、`(cd dist && sha256sum --check SHA256SUMS)` | 由干净的源码副本构建客户端 wheel。逐项核对静态资源、教程内相对链接和配图。保留旧版本，交付目录内 13 个文件校验通过 |
| `python scripts/verify_workbench.py 新版目录 --previous 旧版目录` | 实际解压的 Linux 包执行 0.1.1 → 0.1.2 → 0.1.1。偏好、模板、5 个模拟实验和候选索引均保留。另用独立临时目录测试两版读取深色偏好，0.1.2 接收只含语言和环境的旧请求后仍保留主题 |
| `bash -n scripts/build_workbench.sh`、CI YAML 解析、`git diff --check`、`git diff --cached --check` | 通过。使用临时索引纳入新增文件，核对当前工作区相对于 0.1.1 的变动。真实暂存区保持原样 |

### 界面复核与性能

- 开发时的键盘测试发现两处焦点问题。弹窗的自动聚焦抢走了输入光标，按回车选中实验后焦点回到工具栏又触发搜索。现等弹窗完成聚焦后再选中输入框，并阻止同一次回车重复触发。复测覆盖搜索、取消、方向键循环选择和连续打开。补充模拟输入法确认事件后，`npm run e2e -- tests/appearance.spec.ts -g 'experiment finder' --repeat-each=3` 连续 3 次通过。未在 Windows 系统输入法上实测。
- 从真实解压的 Linux 版打开演示环境，用 320 至 2560 像素的 19 种宽度检查 9 个页面的中文浅色和英文深色组合。342 次检查中页面横向溢出为 0。分析、结构、日志页的刷新按钮向右借用 6 像素页边距，仍在窗口内。宽表格局部滚动。截图取自 Linux 上的 Chromium，使用模拟数据。
- 10 万条模拟记录测试在 AMD EPYC 9654 主机上完成，可见 64 个逻辑 CPU。100 组各 1,000 条，模拟、索引和列表刷新合计 34.341 秒。10 次体系切换为 127 至 529 毫秒，翻页 385 毫秒，筛选 457 毫秒。计时截至目标表格更新，未计入真实计算、远程传输和后续按需加载的三维文件。测试期间另有布局检查，数值供本次回归参考。

### Windows 包与限制

`CryoXplorer-0.1.2-windows-desktop-x86_64.zip` 共 18,211,316 字节、730 个文件，SHA-256 为 `24200955709cabc89fb05ab2add48c5d40c2f5a20f341c7a18c45c45eb6396fa`。重新构建后以随包的 `SHA256SUMS` 为准。

- 用 `file`、Python `zipfile` 和包元数据检查 Windows GUI x64 启动器、相对解释器路径、入口源文件、DLL 架构、归档路径、CRC 和依赖关系。桌面包 23 个 Python 包，浏览器包 16 个。图标用于浏览器标签和程序窗口，EXE 启动器使用原始 distlib 文件，资源管理器中可能仍见启动器的默认图标。
- 在 Linux 的中文及空格路径中解压 Windows 包，加载 EXE 内的实际 Python 入口与随包 pywebview，用 Linux Python、同版本 Linux pydantic_core 及 Chromium 替代 Windows 运行时和原生窗口。有标准流、无标准流两种检查均通过，覆盖启动、深色切换、搜索、三维显示、导出、关闭。检查中未观察到页面外联请求。
- Windows 包为未签名的试用版。当前无 Windows 主机，无法在本机验证双击 EXE、WebView2、文件对话框和 SSH 交互认证。未触发远端 CI。当前环境没有 SonarQube 扫描器。本轮未执行 `real.spec.ts` 或重新提交 AIRSS、GPU 和 Slurm 任务，计算回归的历史记录见下文。

## 2026-12-16 · Windows 桌面试用版 0.1.1

[桌面版使用与自测](../../desktop/README.md) · [Windows 快速说明](../../desktop/README-Windows.txt)

复核范围包括 `desktop/`、客户端启动和 SSH 连接、应用图标、用户提示、Windows 桌面依赖锁、发布脚本和 CI。客户端与前端更新到 0.1.1，Core、Agent、协议和数据目录保持原版本。没有向外部渠道上传或发布，也没有为桌面改动重新提交科研计算。

| 项目和执行命令 | 结果 |
|---|---|
| `python -m pytest client/tests -q --cov=cryox_client --cov-report=term-missing` | 48 通过，0 失败，0 跳过。客户端覆盖率 93%。1 条 Starlette 测试兼容层弃用提示。新增桌面生命周期、错误退出、端口关闭、私密会话、SSH 终端选择、相对路径、旧静态资源和异常归档测试 |
| `CRYOX_PRIVATE_SSH=1 python -m pytest tests/integration/test_agent_ssh.py -q` | 1 通过。Linux 私有 SSH 测试使用临时密钥和模拟 AP，覆盖断线后重连 |
| `npm --prefix frontend run build` 和 `npm --prefix frontend test` | 类型检查、构建和许可证生成成功。5 个测试通过，0 失败，0 跳过。保留 3Dmol 的可选回调提示 |
| `npm run e2e -- tests/history.spec.ts tests/scale.spec.ts tests/workbench.spec.ts` | 用解压后的 Linux 0.1.1 客户端和 Playwright Chromium 测试。8 通过，0 失败，0 跳过。包括真实历史文件只读检查、配置预检、演示任务、结构和导出。10 万模拟候选创建、索引并显示共约 21.6 秒，后续体系切换 218 至 252 毫秒，分页 233 毫秒，过滤 34 毫秒 |
| `ruff check`、`ruff format --check`、`pyright` 及 `pyright --pythonplatform Windows` | Ruff 对 `desktop`、客户端源码与测试、打包和验证脚本共 20 个文件通过。Pyright 检查上述生产代码，两个平台目标均为 0 错误、0 警告 |
| `bandit -r desktop client/src/cryox_client scripts/{bundle_workbench,verify_workbench}.py` | 0 高危，0 中危。7 个低危提示包括 B404 三处、B603 四处。复核 SSH、curl 和本机验证进程参数，均不通过 shell 拼接命令。`-ll` 通过 |
| `pip-audit --disable-pip --no-deps -r client/locks/windows-desktop-cp314-amd64.txt` 和 `npm --prefix frontend audit --audit-level=high` | 本轮未报告已知漏洞。核对桌面锁的 8 个归档、Python 兼容性、许可及微软 WebView2 SDK 随附 DLL。旧版 proxy_tools 的维护与许可差异见[维护手册](../maintenance/workbench.zh-CN.md#依赖和版本评审) |
| `python desktop/fetch.py`、`python scripts/bundle_workbench.py` 的三个目标、`(cd dist && sha256sum --check SHA256SUMS)` | 交付目录 9 个归档和 wheel 的校验均通过。旧版本独立保留。两份新版 Windows ZIP 的全部条目 CRC、大小写冲突、路径、包依赖、图标和前端资源核对通过 |
| `python scripts/verify_workbench.py 当前目录 --previous 旧版目录` | Linux 真实解压包按 0.1.0 → 0.1.1 → 0.1.0 启动，使用临时数据目录，偏好、模板、5 条演示实验和候选索引均保留 |
| `bash -n scripts/build_workbench.sh`、CI YAML 解析、Git 差异和空白检查 | 通过。Windows CI 包含原生 EXE 自测，未触发远程工作流。当前环境没有 SonarQube 扫描器 |

### Windows 桌面包复核

`CryoXplorer-0.1.1-windows-desktop-x86_64.zip` 共 17,964,549 字节，729 个文件。此份构建的 SHA-256 为 `5b450430818e7096495cf074a9d6d439fada2f4828e7a4851f8869ce906fa5cb`。每次重新构建应使用新生成的 `SHA256SUMS`。

- 用 `objdump -p` 和 ZIP 检查确认启动器为 Windows GUI x64，指向同目录的 `_runtime\pythonw.exe`。检查 EXE 内的 `__main__.py` 与源文件逐字节一致。按照 Windows CPython 3.14 条件检查 23 个包的活动依赖及版本。未混入私钥、会话、用户数据或模型文件。
- 发现旧 wheel 构建目录可能残留过期的前端文件。改用干净目录重打包，并逐项比较静态资源文件名及哈希。无控制台模式关闭对标准输出流的依赖。旧版 MSHTML 渲染器不能打开私密会话。首次客户端测试误以为延迟创建的日志文件必然存在，现显式触发一项受控的校验错误，验证日志不含会话凭据。
- 在 Linux 的中文和空格路径解压实际 Windows ZIP。以 Linux Python 和同版本 Linux pydantic_core 加载 EXE 内的应用入口及随包 pywebview Python 层，使用 Playwright Chromium 替代 WinForms 与 WebView2。带标准流和没有标准流两种条件均通过。显示五条演示记录、三维画布、语言切换、ZIP 下载及关闭流程正常，未观察到外部资源请求。
- 试用包未签名。当前构建机没有 Windows，无法实际执行 Windows PE 启动器、CPython 3.14 Windows 扩展、.NET 和原生 WebView2。真实 Windows 文件对话框、三维加速、密码和动态验证码登录仍待实测。Linux 的替代渲染测试不能证明这些功能在 Windows 上可用。桌面改动未影响计算内核，原有科研回归记录保留在下方。

## 2026-12-16 · 浏览器试用版 0.1.0

本次在 2026-12-16 验证 Core/Agent `0.2.0+workbench.1`、客户端和前端 `0.1.0`、可选外部适配器 `0.1.0+workbench.1`、本机 API v1 与 Agent 协议 1。Linux 浏览器版在 Slurm 分配的节点执行了真实 CPU 和 GPU 计算，另验证了工作台提交和控制 Slurm 作业。Windows 便携包完成构建与静态核验，等待 Windows 原生验收。未发布到外部渠道。

### 验证范围

- 复核 `src/cryoxplorer/` 下的版本、CLI、AIRSS 种子渲染、工作流预检与发布、本机执行和 `agent/`，以及直接调用的记录校验、调度、筛选和匹配逻辑。保持原 CLI 参数、入口和计算包基础依赖。新增参数使用可选项。
- 检查 `client/src/cryox_client/` 的会话保护、SSH 参数、偏好和诊断、增量同步、查询和导出。检查 `frontend/src/` 的表单、模板、监控、图表、晶胞、轨迹、语言切换和日志。
- 检查 `generation/deep_resources.py` 和 `external/generators/` 的外部适配器定位、构建、兼容性工具、发布物、两套依赖锁、文档、示例配置、工作台测试和 `.github/workflows/ci.yml`。审查源代码及新增文件，用户已有的 `tests/user/` 保持原样，不属于本次测试范围。

### 自动化检查

在仓库根目录按[开发环境说明](../maintenance/workbench.zh-CN.md)准备隔离的客户端依赖。每次本地 Python 和检查命令均先执行 `source ~/.Structure-search/bin/activate`。临时构建包与客户端扩展放在独立目录。没有升级共享的科学环境。

| 检查 | 实测结果 |
|---|---|
| `python -m pytest tests/unit tests/integration -q --cov=cryoxplorer --cov-report=term-missing -rs` | 651 通过，0 失败，9 个需显式启用的用例跳过。覆盖率 86%。两条警告来自 pymatgen CIF 坐标舍入和 TCSP 测试中缺少待替换元素 |
| `python -m pytest client/tests -q --cov=cryox_client --cov-report=term-missing` | 36 通过，0 失败，0 跳过。覆盖率 93%。Starlette 的 TestClient 提示 httpx 兼容层将弃用 |
| `CRYOX_PRIVATE_SSH=1 python -m pytest tests/integration/test_agent_ssh.py -q` | 1 通过。用临时密钥、系统 ssh 和 `sshd -i` 建立私有通道，关闭会话后恢复独立进程，模拟 AP，不使用既有 SSH 账号配置 |
| 显式启用 8 个原有科研集成测试 | 第一次 7 通过，PyXtal + AP 的 NaCl 在 180 秒时限内未完成。原用例按原参数单独复测通过，耗时 32.56 秒。见下文的独立长时限样例 |
| `npm --prefix frontend test` | 5 通过。覆盖种子原文与重复指令、参数范围、非正交晶格换算和扩胞 |
| `npm --prefix frontend run build` | vue-tsc、Vite 和前端许可证清单生成通过。3Dmol 可选字符串回调有直接 eval 提示。工作台使用几何数据，内容安全策略未开放动态求值 |
| `npm run e2e` 在 `frontend/` 分两组执行 | 解压后的 Linux 客户端通过 8 个浏览器用例，在计算节点通过 1 个真实 GPU 搜索用例。此前另用同一搜索用例验证了 CPU。首次 GPU 测试在设备控件定位处超时，648320 未提交计算。按可访问角色和名称定位后复测通过。测试浏览器为 Playwright Chromium，未观察到外部资源请求或测试所监控的 WebGL 错误 |
| `ruff check`、`ruff format --check` | 本次涉及的 36 个 Python 文件全部通过。扩到仓库受版本控制的源码、测试和本次 Python 修改共 150 个文件，lint 通过，格式检查有 1 个已有的换行问题，位于未改动的 `src/cryoxplorer/workflow/loop.py:81`。保留原文件，仓库级格式检查仍会报告 |
| `pyright src client/src/cryox_client scripts/{benchmark_workbench,bundle_workbench,client_entry,prepare_torchsim_ap,verify_workbench}.py` | 0 错误，0 警告 |
| `bandit -r` 覆盖 Agent、客户端、打包工具和本次改动的 Core 文件 | 0 高危，0 中危，23 个低危提示。B404 导入 subprocess 10 个，B603 无 Shell 的子进程调用 11 个，B607 通过 PATH 定位 Git 2 个。审阅了可执行文件、固定参数和可输入字段。计算环境应使用受信任的 PATH。`-ll` 门槛通过。构建脚本解压限制路径和文件类型、逐文件新建 |
| `npm --prefix frontend audit` 与两份 `pip-audit --disable-pip --no-deps -r client/locks/…` | 前端与两套锁定版本本次未报告已知漏洞。早期复用科研环境版本的候选清单曾报告 7 条含重复项的告警，涉及 anyio 4.12.0、idna 3.11、setuptools 80.9.0。最终客户端锁使用独立版本。没有对整个科研环境做升级或安全认证 |
| `bash -n scripts/build_workbench.sh`、CI YAML 解析、Git 差异与空白检查 | 构建脚本及四个 CI 作业定义解析通过。没有推送代码或触发远程 GitHub Actions |
| SonarQube | 该环境没有可用的 sonar-scanner，未执行 |

核心测试与客户端测试覆盖率分别统计。单独的真实作业、浏览器测试和显式启用的集成测试不计入这两项覆盖率。核心测试默认跳过的 9 个用例在本次工作中分别显式执行过，运行环境和时间不同。

### 科研结果与故障处理

| 场景 | 验收证据 |
|---|---|
| 从 Linux 包创建 Si 搜索 | AIRSS + Symmetrix/MACE。648315 使用增加运行库提示前的构建，CPU 得到 `Si-261216-221739-98a7bc`，−4.490165 eV/atom。648321 使用最终构建，RTX 4090 得到 `Si-261216-222405-9fd51a`，−5.181579 eV/atom。两次都从界面新建，刷新后看到完成、一个已收敛候选及前后晶胞。两条记录都用最终安装版 Agent 和 `select_lowest_energy_structures` 复核，编号与焓和页面一致 |
| Slurm 提交和续跑 | 通过安装版的本机 API 建立独立 Si 纯生成实验。预检未建运行目录。重复同一提交只登记一次。只停止所属作业 648304，重复续跑请求只新增一个作业 648305。关闭客户端，用空目录重启并恢复登记，看到 1 个 GENERATED 结构，可读取 Si 晶胞。`sacct` 核对前者 CANCELLED，后者 COMPLETED |
| 计算节点探测与慢启动 | 648294 用短 srun 读取节点工具和模型可见性。此前 648284 在 180 秒时限达到时记录 INVALID，未参与排名。单独用 600 秒时限提交的 648285 得到 −5.181655 eV/atom。校验了结构、ZIP、匹配与下一阶段输入 |
| 其他生成器 | PyXtal 的 NaCl 配置通过 Agent 提交，648296 的 AP 阶段约 330 秒，−3.381894875 eV/atom，与原选择函数一致。TCSP 做了本地资源推断、基线及 AP/ASE 路径测试 |
| 只读登记 | 最终安装版 Agent 分两组各登记 7 份历史运行，覆盖 5 种生成器、schema 3 和 4，核对汇总、结构和压缩包。两组 239 和 226 个原文件前后 SHA-256 完全一致。另行检查指向同一目录的符号链接被拒绝 |
| 外部生成器 | 648312 检出旧适配器不匹配。在独立测试目录使用与发行版逐文件相同的适配器源码。648313 通过安装版 Agent 在 RTX 4090 各采样一次，CrystalFlow 固定组成与无条件任务得到 NaCl、NdNi3H2CSe，MatterGen 条件与无条件任务得到 Li13O5、Mn6SbO11。逐项核对生成状态、三维读取和 ZIP。该次分配最后的独立 Si 弛豫失败，整组作业退出码为 1。四个生成任务各自成功。随后增加预检，并用匹配和过期适配器验证。旧版在申请 GPU 或创建运行前被拒绝 |
| Symmetrix CUDA | 648313 的 Si 弛豫无优化证据，未进入排名。648316 以相同计算器对 Si 求力，定位为无法加载 `libcudart.so`。仅在测试进程的 `LD_LIBRARY_PATH` 使用站点提供的 CUDA 13.2 库目录，未改系统、未新建库链接。648317 得到 −5.181479 eV/atom，648321 再次通过。新检查在加载工具包前返回 false，加载后为 true。AP 在两次成功作业退出时仍打印 `Kokkos::Cuda ERROR: Failed to call Kokkos::Cuda::finalize()`。退出码为 0，收敛标记、原文件和数值均通过核验。上游清理报错仍需跟踪 |
| 多阶段输入 | 从 648297 的已收敛 Si 候选冻结 CELL，原始 RES 摘要保持不变。648299 使用 ASE/MACE，得到 −5.106215 eV/atom，保留轨迹。浏览器还对历史未收敛轨迹切换了属性、帧和并排对比 |
| torch_sim 实际输出 | 原版 AP 的 648298 没有写出明确的收敛标记。记录保留 INVALID，前端显示原始原因。按[独立副本说明](../maintenance/workbench.zh-CN.md)在单独目录保留优化器真实判断后，648300 的新运行写出 True，结果 −5.107767 eV/atom，和先前 RES 里的数值一致。未修改原安装和旧记录 |
| 混合批次 | 用两个不同 Si 输入，FIRE、1 步、0.1 eV/Å。648301 逐一弛豫，648302 单批同时弛豫。均为一份 CONVERGED 和一份 NONCONVERGED，分别为 −5.107817 和 −4.333855 eV/atom。复核 extxyz 中最大力约 0 和 1.98947 eV/Å，最大绝对应力分量约 0.538 和 12.770 GPa，符合该 AP 的 force_stress 判断。默认 Top 10 只显示一条并提示不足。浏览器导出得到一组 CELL、RES、CIF、CSV 和来源清单，确认匹配与冻结新输入不会提交作业 |

648319 使用相同两个冻结 Si 输入和独立适配的 AP 在 GPU 上批量重放。状态仍是一份收敛、一份未收敛，记录值分别为 −5.107816 和 −4.333855 eV/atom。相对 648302 的最大差为 0.000001 eV/atom。各次 AIRSS 搜索使用独立随机结构。数值仅用于同一条记录在不同读取路径之间的核对，不应将不同随机运行的数值作为一致性标准。

发现并处理了网络文件系统上控制记录早于结果文件可见的情况。早期一次轮询在 DONE 后立即读取，候选页为空。客户端现在单独显示索引是否完整，对暂不可见的新文件保留未确认游标，稍后重新同步。损坏和校验不匹配不会进入排名。另覆盖乱序提交、密集目录分页、缓存损坏隔离、错误请求、磁盘已满、请求重放、Slurm 身份不符、路径逃逸和导出期间新增候选。

### 10 万候选性能

环境为 Linux x86-64、内核 5.14、glibc 2.34、AMD EPYC 9654，可见 64 个逻辑 CPU，主机内存约 125.8 GiB，CPython 3.12.9。每组 1,000 条，共 100 组。下表来自同一台机器上的两种独立测试。

| 测量 | 耗时或容量 |
|---|---:|
| `python scripts/benchmark_workbench.py --parent /tmp`，ext4，构造并写入模拟元数据 | 7.521 秒 |
| SQLite 文件 | 41,500,672 字节，约 39.58 MiB |
| 100 个体系汇总 | 74.63 毫秒 |
| 逐体系按 50 meV/atom 窗口筛选、取第二页，100 次中位数 / 最慢 | 2.71 / 2.99 毫秒 |
| Linux 包浏览器演示，含模拟生成、索引和界面刷新 | 24.806 秒 |
| 建库后切换 10 个体系，从点击至表格更新 | 226–244 毫秒 |
| 浏览器翻到第 2 页 / 将窗口设为 0 | 237 / 33 毫秒 |

这组数据在当前主机达到普通交互小于 1 秒的目标。模拟索引未包含 SSH 传输、10 万个原始文件的读取与哈希验证，也不代表 10 万次真实弛豫性能。浏览器测量截至表格内容改变，三维文件和图形单独按需加载。

### 打包与复核

运行 `bash scripts/build_workbench.sh .local-build/win/runtime.zip .local-build/win/wheels` 以及 `(cd dist && sha256sum --check SHA256SUMS)`。检查全部 wheel 的 Python 源文件、前端资源与工作树相符，校验 Linux 可执行位和 Windows ZIP CRC、文件名大小写冲突、归档相对路径、解释器与本地扩展。按 CPython 3.14、Windows x64 的依赖条件核对包内 16 个 Python 发行项。两套包均含使用说明和许可证材料。

另在空白临时目录只检出前端源码和锁文件，使用本机 npm 缓存执行 `npm ci --ignore-scripts --offline`、`npm run build`、`npm test`。5 个用例全部通过。用 `diff -qr` 比较全部静态资源，与打包时的前端文件逐字节相同。检查仓库与解压包内相关教程的 82 个本地链接，未发现缺失文件。

- Linux 解压包约 21.9 MB。用 `python scripts/verify_workbench.py 当前解压目录 --previous 上次解压目录` 测试空数据目录、含中文和空格的路径、保存偏好和模板、升级及切回。两个目录都是本次 0.1.0 的不同构建，保留 5 个实验及索引。尚无旧版客户端可做正式的跨版本迁移测试。
- 用 `python -m pip install --no-index --no-deps --target 临时目录 dist/cryoxplorer-*.whl` 在已有科学依赖上隔离验证 wheel。核对实际导入位置、`cryox agent --check` 与上述 GUI 计算。另在空目录用 `--prefix` 安装，检查外部生成器基准文件从安装目录读取。构建时对 Core 与适配器 wheel 分别安装，对照三个适配器源文件逐字节核验。没有在完全空白的 Linux 环境离线重建 AP、模型和 GPU 工具链。
- Windows x64 便携 ZIP 约 16.7 MB。当前没有原生 Windows 主机，启动、中文路径、SSH 认证、文件导出和 WebGL 仍需 Windows 运行验证。桌面模式测试了启动器生命周期，原生 pywebview 与 GTK WebKit、Qt WebEngine 或 WebView2 未实测。

### 可复核范围

真实科学集成测试在分配的 Linux 计算节点使用现有 AP、buildcell 和模型。启用 `CRYOX_RUN_AP_INTEGRATION`、`CRYOX_RUN_PYXTAL_INTEGRATION`、`CRYOX_RUN_TCSP_EXPORT_INTEGRATION`、`CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION` 后分别执行 `tests/integration/` 下的 `test_native_workflow.py`、`test_pyxtal_workflow.py`、`test_tcsp_export.py`、`test_tcsp_workflow.py`。本次首次超时的单例为 `test_native_pyxtal_generation_and_ap_relaxation`。

浏览器用例由 `frontend/tests/` 提供。历史用例用获准的独立测试工作区，`CRYOX_TRAJECTORY_RUN` 指向有轨迹的 Si 运行，`CRYOX_INVALID_RUN` 指向缺少收敛标记的运行，`CRYOX_MIXED_RUN` 指向上述先收敛后未收敛的两条 Si 记录。`CRYOX_GPU_PROFILE=mg-chemical` 验证已登记的 GPU 配置，不实际提交。`CRYOX_UI_SCALE=1` 运行规模测试，`CRYOX_REAL_GUI=1` 才启动新的本机 Si 作业，加设 `CRYOX_REAL_CUDA=1` 在已分配的 GPU 上运行。具体操作见[维护手册](../maintenance/workbench.zh-CN.md)。

未在真实外部 SSH 服务器上输入密码、动态验证码，未验证站点注销回收和用户级 systemd 策略。MatterGen 和 CrystalFlow 使用本地已准备的依赖、模型和受信任 YAML，验证范围为小样生成与历史结果，不含大规模训练或吞吐评估。未对本项目做公开发布、平台签名或外部安全认证。
