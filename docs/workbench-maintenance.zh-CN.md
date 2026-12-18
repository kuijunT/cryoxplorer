# CryoXplorer 工作台开发与维护

[第一次使用](workbench.zh-CN.md) · [验证记录](workbench-validation.zh-CN.md) · [版本记录](../CHANGELOG.md) · [Windows 桌面版](../desktop/README.md)

## 先找到要改的地方

界面、客户端和计算端同在一个仓库。三个模块各自声明依赖。先看一个用户操作如何到达计算端，再决定要改哪一层。

```text
点击“检查参数”    frontend/src/views/NewExperiment.vue
  → 浏览器请求     frontend/src/api/index.ts
  → 本机校验       client/src/cryox_client/api/models.py
  → 选择环境       client/src/cryox_client/workbench.py
  → 本机管道或 SSH client/src/cryox_client/connections/
  → 收到 validate  src/cryoxplorer/agent/service.py
  → 构造参数       src/cryoxplorer/agent/planning.py
  → 预检           src/cryoxplorer/workflow/request.py 的 plan_run
  ← 返回体系、目录、种子预览和确认摘要
```

| 需求 | 入口 | 验收重点 |
|---|---|---|
| 页面、配色、布局 | `frontend/src/App.vue`、`styles/`、`views/` | 两种语言、窄屏、键盘、等待和错误状态 |
| 新按钮、表格、图表、晶体 | `frontend/src/components/` | 单位、空值、切换实验时释放资源 |
| 文案与状态 | `frontend/src/locales/`、`stores/workspace.ts` | 避免把完成翻译成收敛 |
| 实验模板与连接 | `client/src/cryox_client/settings.py`、`connections/` | 只保存连接信息、环境目录和计算参数，写入失败保留旧文件 |
| 存储位置和文件 | `agent/storage.py`、`agent/files.py`、`cryox_client/api/download.py`、`StoragePicker.vue`、`ExperimentFiles.vue`、`FileBrowser.vue` | 限定授权根和实验身份，旧目录兼容，重连、分页、分块传输和文件变更 |
| 首屏与连接 | `views/Welcome.vue`、`components/SshWizard.vue`、`NodePanel.vue`、`ExecutionDefaults.vue` | 新用户选择环境，旧用户沿用设置，认证仅在终端完成 |
| 资源记录和报告 | `agent/monitor.py`、`sampler.py`、`usage.py`、`accounting.py`、`cryox_client/usage.py`、`ResourceMonitor.vue` | 进程身份、并行时间与峰值、缺失区间、离线缓存、Slurm 记账 |
| 排名、同步、ZIP | `client/src/cryox_client/cache/`、`export.py` | 同组成、同条件、快照、校验和、来源 |
| 计算资源与安全 | `src/cryoxplorer/agent/resources.py`、`probe.py` | 可信路径、资源登记、登录节点与计算节点分开 |
| 生命周期 | `agent/manager.py`、`execution.py`、`slurm/` | 重复提交、终端退出、停止对象、续跑、部分提交 |
| 候选和分析 | `agent/artifacts.py`、`agent/stages.py` | 记录与文件一致，原始结果只读 |
| 桌面应用 | `desktop/windows_entry.py`、`client/src/cryox_client/launcher.py` | WebView2、独立窗口、无控制台启动、关窗释放本机端口 |
| 打包与升级 | `scripts/build_workbench.sh`、`scripts/bundle_workbench.py`、`scripts/verify_workbench.py` | 两个平台的原生启动与旧数据兼容 |

### 调整视觉样式

`frontend/src/styles/main.css` 定义通用字体、间距、浅色与深色变量，`shell.css` 负责导航和搜索，`data.css` 负责工作台、图表、结构和表格，`forms.css` 负责参数、设置和弹窗。优先复用现有颜色变量。ECharts 的画布不会自动更新已有图形，`components/chartColors.ts` 在主题改变时读取新色值，图表通过响应式选项重绘。

如需更换标志，修改 `frontend/public/crystal.svg`。在已准备 Playwright Chromium 的开发环境运行 `node frontend/icon.mjs`，更新浏览器和桌面窗口使用的多尺寸 `crystal.ico`。普通构建会直接使用仓库内的图标。每次改变布局后，用 `tests/appearance.spec.ts` 检查中英文、主题持久化、键盘查找、长列表跳转和窄屏导航。手工检查两种主题的图例和坐标轴，再用演示环境刷新 `docs/images/workbench-*.png`。

## 从源码打开工作台

在仓库根目录执行。此工作区的 Python 工具与检查均先激活项目环境。其他机器应先创建自己的项目专用环境。以 Linux x86-64、CPython 3.12、Node 24 为例，以下方式将客户端的运行依赖放在单独的临时目录，保留原计算环境中的包版本。

```bash
source /home/taokuijun/.Structure-search/bin/activate
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
mkdir -p .local-build
deps="$(mktemp -d "$PWD/.local-build/client-XXXXXXXX")"
python -m pip install --target "$deps" --require-hashes --only-binary=:all: --no-deps \
    -r client/locks/linux-cp312-x86_64.txt
export PYTHONPATH="$PWD/client/src:$deps"
python -m cryox_client.launcher --data-dir "$PWD/.local-build/tutorial"
```

用浏览器打开演示环境即可。启动器会分配随机端口，`--no-browser` 可以改为只在终端显示私密链接。真实本地计算需要已安装的 `cryox`，也可在启动前设置 `CRYOX_PROGRAM` 指向绝对路径。客户端启动计算子进程时移除自身的 `PYTHONPATH`。不要用客户端依赖覆盖科研环境。开发结束后退出这个 shell 或撤销临时的 `PYTHONPATH`。

修改 Vue 后，在另一终端执行 `npm --prefix frontend run dev`。它监视源码，写入 `client/src/cryox_client/static/`。刷新原工作台标签页查看更新。修改 Python 后重启本机客户端。修改 Agent 配置后在计算环境页重新检查。发布前必须执行完整的 `npm run build`，它增加类型检查和第三方许可证清单。

## 通信与数据边界

- 只有本机服务监听 `127.0.0.1`。前端与服务同源，静态资源全部本地提供。启动密钥只在当前标签页有效，读取 URL 片段后立即清掉地址栏中的片段。API 校验 Host、Origin、会话，请求写操作还需同源标记。启动终端和浏览器扩展属于本机信任范围。不要转发端口或把启动链接贴进问题单。
- Windows 的浏览器和 Python 客户端无需 ASE、PyTorch 或 AIRSS。本机计算只在 Linux 开放。系统 OpenSSH 在显式测试首次连接时询问主机指纹，重连时要求已知密钥匹配。禁用转发和本地命令。SSH 登录提示留在 OpenSSH 终端。Windows 桌面入口在需要时为 SSH 启动终端，也可用 `CryoXplorer-SSH.cmd` 保留交互窗口。私钥、密码、验证码不进浏览器参数和诊断日志。
- 连接向导仅解析本机 SSH 配置中明确列出的 Host 别名。探测程序是随客户端分发的 `agent/node.py` 副本，完整构建会生成 `remote_node.txt`，打包时校验两者一致。它由固定的 `python3 -I -S -B -u` 命令执行，只接收结构化的 `discover`、`node` 和 `activate`。选择环境后核对所有者和权限，限定入口为该环境的 `bin/cryox`，在原通道用 `execv` 启动 Agent。已在 PATH 中的旧连接仍可走固定的 `cryox agent`。不要向命令行拼接网页传入的目录或脚本。
- `agent.json` 只由计算端本人维护，路径见[示例](agent.example.json)。不要将未经审查的历史文件、模型、解释器和 YAML 注册为受信任资源。校验和能发现登记后内容变化，不能证明一个未知来源的模型可信。工作区和历史根须指向真实目录，避免目录树由其他账户写入。
- 正式计算和记录读取都在研究者本人的权限下执行。`slurm_only` 在集群上禁止直接计算。`validate` 不创建运行目录。`probe` 会申请短作业，网页要求另行确认。环境检查能报告工具、模型可见性和版本，无法预判所有元素或驱动组合的兼容性。

设计参考 [OpenSSH 参数](https://man.openbsd.org/ssh.1)、[OWASP 跨站请求防护](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) 和 [OWASP 日志处理](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)。这些控制针对个人工作站场景。共享服务器、多用户权限和公网发布需要独立的安全设计。

### 本机接口 v1

所有路径的前缀均为 `/api/v1`。前端统一调用 `frontend/src/api/index.ts`。不要把命令字符串、凭据或计算端任意可执行路径加入表单。

| 操作 | 接口 |
|---|---|
| 读取环境、偏好、模板、协议 | `GET /environments`、`GET /capabilities?environment=…` |
| 管理环境 | `POST /environments`、`DELETE /environments/{eid}`、`POST /environments/{eid}/check`、`/probe`、`/restore` |
| SSH 探测和运行偏好 | `GET /ssh/aliases`、`POST /environments/{eid}/discover`、`/defaults`，通过 `/check` 选择 `directory` 或直接连接已有 Agent。新向导连接使用 `temporary=true`，保存默认参数后才写入磁盘 |
| 当前连接节点 | `GET /environments/{eid}/resources`，在选择计算端前也可使用 |
| 存储位置 | `GET /environments/{eid}/storage`，以及该路径下的 `POST /check`、`/authorize`、`/browse`、`/mkdir` |
| 实验文件 | `GET /experiments/{id}/files` 读取路径，`POST` 到同一路径列出目录，追加 `/preview`、`/structure`、`/download` 读取文件 |
| 实验资源 | `GET /experiments/{id}/resources`，`task` 选择体系，`window` 可取 300、1800、3600 或 0 秒，`cache_only=1` 仅读缓存 |
| 用量报告 | `GET /experiments/{id}/resources/summary?format=csv` 或 `format=json` |
| 保存偏好、模板 | `POST /preferences` 支持 `theme`（`light` 或 `dark`）和按方法保存的 `pinned`。省略字段时保留原值。`POST /templates` 的模板值为 null 表示删除 |
| 读取和验证输入 | `POST /formulas`、`POST /formulas/validate` |
| 预览、创建、只读登记 | `POST /experiments/validate`、`POST /experiments`、`POST /experiments/import` |
| 查询、停止、续跑 | `GET /experiments`、`GET /experiments/{id}/status`、`POST /experiments/{id}/stop`、`/resume` |
| 汇总、分页、日志 | `GET /experiments/{id}/summary`、`/results`、`/logs` |
| 读取候选、晶体、轨迹 | `GET /candidates/{cid}`、`/structure`、`/trajectory` |
| 匹配、二次弛豫、导出 | `POST /experiments/{id}/compare`、`/stage`、`/export` |
| 重建本地索引、移除登记 | `DELETE /experiments/{id}`，移除登记另加 `?forget=true` |
| 诊断预览 | `GET /diagnostics`，可传 `level`、`experiment` 和 UTC 的 `since` |

`cid` 是客户端为某一环境中已登记运行的任务和尝试生成的随机标识。重建索引后重新获取它。调用 Agent 前客户端解析为 `id`、`task`、`attempt` 和原记录的 SHA-256。实验层和运行层分开，首版每个实验对应一次运行。导出的来源文件保留持久运行身份。

### Agent 协议 1

Linux Agent 只读写标准流。每条消息是一行 UTF-8 JSON。请求上限 4 MiB，客户端限制响应为 32 MiB。正常响应包含相同的 `version`、`request_id` 和 `result`，错误返回 `kind` 与 `error`。调试信息写入标准错误。单次只读连通测试可用以下命令。

```bash
source /home/taokuijun/.Structure-search/bin/activate
printf '%s\n' '{"version":1,"request_id":"example","op":"check","data":{}}' | cryox agent
```

`check`、`formulas`、`probe`、`list`、`validate`、`create`、`import`、`status`、`stop`、`resume`、`records`、`logs`、`structure`、`trajectory`、`compare`、`stage` 和 `export` 是固定操作。外层请求号关联一问一答。内层实验 ID 独立用于创建幂等，提交还要带预检返回的 `preview`。停止和续跑需新的操作 ID。连接中断后不自动重发写入操作。先恢复原实验，核对运行和调度记录。版本不匹配时保留离线缓存，升级后再恢复连接。

`.cryoxplorer/<实验 ID>/` 保存登记、请求标记、进程身份、事件和再弛豫来源。直接执行使用独立会话和运行锁，检测到 systemd 用户驻留时可使用用户作用域。停止时核对 Linux 用户、启动实例、进程启动时刻、机器启动标识和命令行，由该实例处理停止请求。Slurm 只取消提交记录、实时用户、作业名和工作脚本都匹配的数组。计划内断开连接后应检查远端是否回收用户会话。站点不支持长期驻留时使用 Slurm。

### 结构生成、草稿与模板

`frontend/src/components/methods.ts` 维护七种方法的显示名称、输入语义和初始星标。`generator + mode` 唯一确定方法。安装与诊断仍使用软件名称。只读历史记录从冻结任务中取得唯一的 `generation_mode`，混合模式不猜测。模板先读取明确的生成设置，再按登记项、种子、重放或固定阶段信息判断。信息冲突时需重新选择。

`generators` 响应保留原有 `parameters` 示例，新增可选的 `generators[name].fields[mode]`。每个字段声明类型、默认值、范围或选项，校验逻辑见 `generation/parameters.py` 和 `agent/generators.py`。较早的计算端只返回可编辑示例。新客户端隐藏未声明的扩展控件，遇到无法执行的已保存参数时提示更换配置或升级。普通任务仍用表单提交，通用随机搜索沿用 `.cell` 种子接口。

| 方法 | 传递给计算端的字段 | 校验要点 |
|---|---|---|
| 通用随机搜索 | `NFORM`、`SYMMOPS` 或 `SYMMNO`、`SYSTEM`、`MINSEP`、`VARVOL`、`SLACK`、`COMPACT` | 原文保留复杂指令，元素对写入同一行 `MINSEP`。预览和提交都用 `render_seed` 注入当前化学式 |
| 按对称位点生成 | `space_group`、`formula_units`、`seed`、`max_count`、`factor`、`t_factor`、`symprec`、`angle_tolerance` | 常规晶胞，距离用 Å，角度用度。旧配置未写单元数时按 1，新建表单示例为 4 |
| 原型替换 | `topn`、`save_metadata`、`allow_oxidation_fallback`、`target_space_group` | 原型排名后才替换，筛选后再截取。`target_space_group` 省略时沿用登记值，表单明确传 null 可清除筛选。排除数与原因进入 `prepared.json`，全部被排除时在错误中说明 |
| 限定元素集合、扩散生成 | `seed`、`sampling_batch_size`、`n_steps_corrector`、`position_snr`、`cell_snr` | 仅元素集合模式接受 `diffusion_guidance_factor`。适配器把校验后的数值写入固定采样器路径 |
| 固定晶胞组成、流模型生成 | `seed`、`sampling_batch_size`、`ode_steps`、`anneal_coords`、`anneal_lattice`、`anneal_slope`、`anneal_offset` | 模型权重必须与模式一致。固定组成按原始晶胞计数，两个模式均按原有默认退火安排执行 |

`settings.json` 内的 `pinned` 使用方法键，例如 `pyxtal.formula`。空列表表示取消全部可选星标，删除对应键则恢复默认布局。星标、临时输入和预检凭据均不进入模板。模板库的完整副本在目标环境复核，表单内使用模板仅应用已确认的同方法生成参数及数量。草稿 `flowVersion: 2` 的步骤从 0 计数。旧步骤 1、2 合并为 1，旧步骤 3、4 均回到 2 并重新预检。未完成的种子字段只存入 `seedDraft`。

本版用独立计算端和外部环境安装配套 wheel。预检验证模型摘要、外部解释器和适配器源码。挂起或运行中的作业仍使用原有环境和安装目录。参阅[本次验收记录](../reports/implementation/workbench-algorithms-20261218/report.md)。

### 实验位置与文件访问

1. 按 `check.features` 中的 `storage` 和 `experiment_files` 分别启用功能。旧计算端省略新字段。选择自定义路径后若能力不匹配，须中止并提示升级。表单把 `storage` 放在 `settings` 外，预检和提交传入相同的父目录。Slurm 的 `probe` 只有显式传入该字段才检查临时标记，空字符串表示默认工作区。
2. 默认工作区内的 `.cryoxplorer/storage.json` 登记个人存储根及设备、目录身份。NFS 的设备号可能随登录节点改变，计算端结合 `/proc/self/mountinfo` 中的导出源和目录 inode 核对身份。不同节点请使用一致的导出源名称和绝对路径。`.cryoxplorer/<实验 ID>/location.json` 定位新实验，实际的 `entry.json` 和资源记录放在独立实验目录的 `.cryoxplorer/<实验 ID>/` 下。旧登记和只读导入沿用原来的 `entry.json`。备份时保留默认工作区索引和各盘数据。若设备或目录身份变化，先核实原挂载，避免在空挂载点新建同名目录或改写登记。
3. Agent 将文件请求中的 `section` 映射到登记的运行、结构或管理目录。只传相对路径和上一页末尾的文件名。读取时逐级禁止跟随符号链接，排除硬链接和特殊文件。下载按 1 MiB 分块，后续块须匹配首块的文件身份、时间和大小。传输中修改文件会中止下载，请等写入完成再试。结构预览只解析已读取的副本，筛选和导出仍采用候选校验流程。
4. 清空客户端缓存后，重新连接原环境并恢复登记。若提示跳过部分实验，根据实验 ID 核对索引、挂载、读写权限和运行记录。避免将旧版计算端指向新目录进行写操作。

### 资源监控的记录与排查

协议 1 的 `check` 返回 `features`，只有支持 `node_resources` 或 `usage` 的 Agent 才能接收对应的 `node` 或 `usage` 请求。保留未声明能力的协议 1 客户端和旧计算端。CPU 以逻辑核为单位，内存以字节存储，时刻使用 UTC Unix 秒。所有图表使用同一口径。

1. `workflow/loop.py` 获得体系锁后，`agent/monitor.py` 核实控制目录、运行身份和主管进程或 Slurm 数组编号。独立的 `sampler.py` 只跟踪同账号、启动时间匹配的进程树，排除采集进程。通过 `/proc` 和 NVIDIA 进程数据采样。任务结束时，在回收采集器之前读取 CPU 计时。不存在有效登记的 CLI 任务保持原行为。
2. 每次启动写入 `.cryoxplorer/<实验 ID>/resources/<体系序号>/<实例 ID>/`。`summary.json` 为当前实例摘要，`timeline.jsonl` 保存近期记录。超过 30 分钟的数据写入 `minutes.jsonl`，按分钟保留时间权重、覆盖、峰值与对齐并行峰值所需的时间片。采集失败时保留科学计算，不能用节点级负载填补样本。
3. `agent/usage.py` 核对身份、序号和路径，每页最多 2,000 点、256 个实例。同步时重建 `resources/summary.json`。`accounting.py` 以已提交作业、用户名、作业名和数组索引筛选 `sacct`。`JobID` 保留数组下标。计费只使用作业行，`.batch` 的 MaxRSS 单独展示。调度查询缓存至少 10 秒。
4. SQLite 的 `resource_sync`、`resource_instance` 和 `resource_sample` 在同一事务中保存同步时间、实例游标和曲线。`resource_minute` 缓存各体系按时间对齐后的实验汇总。新样本只让受影响的分钟失效，下一次读取时重算。重连会接着读，清除索引后可以重新同步。界面只在查看活动页时刷新曲线，单次最多 600 点。CSV 由本机生成。排查时先核对实验 ID、实例 ID 和采样时间，再比较 Slurm 分配与实际观测。旧记录无进程树时应明确标记已有的 AP 计时来源。

## 如何保证分析结果可信

1. 运行清单和提交记录是原始依据。客户端只缓存登记、状态和数值，首次索引时核对提交内容及结构文件摘要。每页最多 512 条，用连续尝试序号、乱序记录集合和记录目录时间戳增量读取。网络文件系统上，新提交的文件短暂不可见时稍后重试。已提交记录应视为不可修改。手动修改原文件后按实验重建索引。
2. 前台可见时默认每 5 秒更新活跃任务，调度查询复用核心 10 秒缓存。候选表每页 100 条。快照、索引是否完整和任务是否结束是三个独立概念。`DONE` 仅表示达到停止条件。`CONVERGED` 对应已核验的收敛候选。`NONCONVERGED`、`INVALID` 和 `GENERATION_FAILED` 不进入低焓排名。
3. 在同一实验、任务和实际约化组成内，计算 `H = energy_ev / atom_count`，单位 eV/atom。差值 `ΔH = (H − Hmin) × 1000`，单位 meV/atom。按焓、候选名和尝试序号依次排序，窗口含上界，浮点容差为 10⁻¹² eV/atom。实验之间单列压力、方法和模型摘要，先判断条件是否相同。
4. 结构读取和导出都重新核验选中记录及结构。导出在 SQLite 事务中确定候选快照，释放读锁后才经 Agent 核验，完整 ZIP 准备好后再返回。原始 CELL、RES 与 CIF 的来源见用户教程。轨迹只读已有 ASE 数据，不触发新计算。
5. 只对明确选择的同一组做相似性分析。未提供参考 CIF 时，以首个匹配代表归组，不删除候选。二次弛豫会根据已验证的 RES 保存新 CELL 和来源摘要。重放已有生成目录时会排除未经登记的输入，发现额外文件则中止并提示核对。

## 记录与排障

| 现象 | 先检查 | 处理 |
|---|---|---|
| 远端命令找不到 | 在真实终端执行 `ssh 别名 'cryox agent --check'` | 检查非交互 shell 的 PATH、主机指纹和密钥，移除标准输出上的欢迎语 |
| 提交后连接失效 | 控制目录和操作记录、Slurm 队列 | 先恢复登记，查原有 ID，避免重复创建 |
| 没有低焓候选 | 每体系提交状态和 `worker.log`、`generation.log`、`ap.log` | 切到全部候选，区分未收敛、生成失败、超时和仍在索引 |
| 图表和文件不一致 | 原始校验和、可用磁盘、最近同步时间 | 核对原文件后重建本地索引。缓存损坏时保留 `damaged-*.sqlite3` 并恢复计算端登记 |
| 进程或集群身份不符合 | `process.json`、`submissions/` 和站点调度器 | 停止进一步写入，核对运行归属，不能根据猜测的 PID 或作业号操作 |
| 计算节点无法加载模型 | 节点检查、权重路径、环境版本和驱动 | 在相同资源条件下跑一个小样，避免在登录节点加载大模型 |
| Symmetrix CUDA 没有优化记录 | 查看计算节点的 `libcudart.so` 和 `symmetrix-xl`，对照 AP 日志 | 在启动 Agent 的环境中加载与后端和驱动匹配的站点工具包，重连后再试一条。库名检查只在独立子进程内加载动态库，不验证驱动、硬件或模型 |
| 外部适配器不匹配 | 对照 YAML 中独立解释器与本次生成器 wheel | 在另一个已准备的生成器环境安装同批次 `cryoxplorer_generators` wheel。切换 YAML 后再预检。保留旧任务仍在使用的环境 |

计算日志跟随原运行保留。实验操作使用 `events.jsonl`，客户端诊断在用户目录 `logs/`，每个文件约 2 MB 共 5 份，启动和跨日写入时清理 30 天前记录。诊断只记录固定标识、时间、操作、级别和异常类型，用户预览后手动导出最近 300 条。不要在诊断里插入请求体、密钥、密码、命令、路径或原始异常。科研参数、原始日志和来源文件可能含研究内容，分享前另行核对。

### 本机 torch_sim 兼容性

先从一个候选检查 AP 输出。如果 RES 已明确包含 `REM ML Relax converged True` 或 `False`，无需使用本节工具。部分 AP 实现会返回几何和能量，即使达到步数上限也会返回状态。结束码、能量和文件存在都不足以证明收敛。缺少标记时原记录保持 `INVALID`，不进入排名。

本仓库的 [独立副本工具](../scripts/prepare_torchsim_ap.py) 只适用于本次实测的 AIRSSpy 0.1.4 本地分支和 torch-sim-atomistic 0.6.1。它核对两个实现文件的 SHA-256、包版本和目录类型，拒绝未知实现与已有输出目录。它把本机的 AIRSSpy 源目录复制到新的个人目录，只在副本中补上逐体系的布尔值。对 force 和 force_stress 模式，调用优化器原有的 `conv_fn` 检查恢复到原顺序的最终状态，要求每个输入恰好有一个布尔结果。energy 模式需要额外历史值，工具保持它原来的行为。未改动静态计算、科学判据、安装目录或旧结果。该工具从不由客户端自动执行，离线包也不分发 AP 本身。

以下命令只在计算机器上单独使用，建议在一次性终端中执行。工作区示例先激活原项目环境，其他机器应使用自己为此版本准备好的科研环境。保留生成的目录直到所有引用它的作业都结束。

```bash
source /home/taokuijun/.Structure-search/bin/activate
python scripts/prepare_torchsim_ap.py "$HOME/cryox-ap-torchsim-trial"
export PATH="$HOME/cryox-ap-torchsim-trial:$PATH"
command -v ap
ap run relax --help
cryox agent --check
```

只在上述终端内启动客户端，或者在指定的计算端环境里设置同样的 PATH，再连接新的 Agent。原始 `run.json` 记录 AP 的绝对路径及启动器哈希，私有启动器会校验修改后的模块摘要。使用小规模的新实验验证，用 `ap.log`、RES、extxyz 和原始提交记录核对状态。对比测试分别用了逐个弛豫和每次两个结构的弛豫，见[验证记录](workbench-validation.zh-CN.md)。退出临时终端就可恢复原 PATH。使用其他版本时应在相应的 AP 维护分支核对其优化器和输出格式，不要移除哈希检查或手动修改存档。

## 依赖和版本评审

2026-12-16 的试用版在 `frontend/package-lock.json` 固定浏览器与构建依赖，在 `client/locks/` 维护三份 Python 包和 SHA-256 清单。Linux 清单包含构建工具。两个 Windows 包共用 `windows-cp314-amd64.txt`，桌面版增加 `windows-desktop-cp314-amd64.txt`。只对对应系统和 Python ABI 使用对应清单。客户端的测试依赖不进入离线包。

| 项目 | 固定版本与许可 | 维护和兼容性核对 |
|---|---|---|
| [Vue](https://www.npmjs.com/package/vue) 与 [Element Plus](https://www.npmjs.com/package/element-plus) | 3.5.47 / 2.14.9，MIT | Vue 3 组件按需导入，Element Plus 该版本发布于 2026 年 11 月 |
| [ECharts](https://www.npmjs.com/package/echarts) | 6.1.0，Apache-2.0 | 2026 年 5 月版本，只注册柱状、散点、折线、饼图和所需组件 |
| [3Dmol](https://www.npmjs.com/package/3dmol) | 3.0.0，BSD-3-Clause | 2026 年 11 月版本，按需载入约 580 KB 的三维代码，两个面板各自持有 WebGL 上下文 |
| [Vite](https://www.npmjs.com/package/vite) / TypeScript | 8.4.4 MIT / 5.9.3 Apache-2.0 | 开发与打包用 Node 24，离线运行不依赖 Node |
| [FastAPI](https://pypi.org/project/fastapi/0.168.1/) / [Uvicorn](https://pypi.org/project/uvicorn/0.58.0/) | 0.168.1 MIT / 0.58.0 BSD-3-Clause | 均为 2026 年 12 月发布，已用 CPython 3.12 在 Linux 实测。Windows 使用 CPython 3.14 的匹配二进制轮子 |
| [PyInstaller](https://pypi.org/project/pyinstaller/6.22.3/) | 6.22.3，GPL v2 或更新版本，含引导程序例外 | 2026 年 9 月版本，Linux x86-64 目录分发，目标系统需兼容构建主机 libc |
| [pywebview](https://pypi.org/project/pywebview/6.2.1/) | 6.2.1，BSD-3-Clause | 2026 年 4 月版本。仅在桌面窗口加载，Windows 使用 WebView2，禁止向旧版引擎加载私密链接 |
| [pythonnet](https://pypi.org/project/pythonnet/3.2.1/) 与 clr_loader | 3.2.1 与 0.3.1，MIT | 2026 年发布，轮子覆盖 CPython 3.14。Windows x64 使用 .NET Framework |
| cffi、pycparser、bottle | 2.1.1 MIT-0、3.12 BSD-3-Clause、0.13.5 MIT | 2026 年发布。选用 CPython 3.14 x64 对应扩展，省略 bottle 独立命令脚本 |
| [proxy_tools](https://pypi.org/project/proxy-tools/0.1.0/) | 0.1.0，PyPI 标 MIT，[上游](https://github.com/jtushman/proxy_tools/blob/master/LICENSE.txt)附 BSD 许可 | 2014 年发布，维护活动有限。保留元数据和上游许可，只读取校验过的模块，避免执行安装脚本 |
| [distlib](https://github.com/pypa/distlib/blob/0.4.2/PC/launcher.c) | 0.4.2，PSF-2.0，Windows 启动器单独附 BSD 许可 | 2026 年 6 月发布。仅嵌入 64 位图形启动器，应用使用相对路径定位随附解释器 |
| [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49) | 1.0.3856.49，微软随包许可和第三方声明 | 核对 pywebview 随附 DLL 和 SDK 归档，许可放在 [NOTICE.txt](../desktop/NOTICE.txt)。系统运行时独立安装和维护 |
| SQLite、OpenSSH、CPython | Python 自带 SQLite，SSH 使用操作系统版本 | 由运行环境维护，Windows 内嵌 Python 由发布维护者跟踪升级 |

依赖评审同时检查锁定版本、运行平台轮子、活跃发布记录、许可证、漏洞与体积。前端第三方声明在 `static/THIRD_PARTY_NOTICES.txt`，Linux 的 Python 许可放在 `licenses/`，Windows 保留解释器许可和包的 `dist-info`。前端构建器对 3Dmol 可选的字符串回调提示直接求值风险。界面只传入结构化几何数据，内容安全策略禁用动态脚本求值。不要放宽策略来消除构建提示。

`npm audit` 和三份锁定清单的 `pip-audit` 结果见[验证记录](workbench-validation.zh-CN.md)。首次筛选复用现有环境版本时，anyio、idna 和 setuptools 有已知安全告警。发布清单选择了单独核验的版本。旧科研环境保持原样。后续更新应重新审查依赖，尤其是原生扩展、跨平台安装和许可证，保留旧锁文件用于回滚。

## 自测和发布

在功能或修复分支上开发，保持原 CLI 参数和测试兼容。开发测试用私有目录，在 Linux 计算节点才运行真实计算。每条新 shell 都要先激活项目环境。以下命令以已准备好上述客户端依赖的终端为例。若缺少测试工具，按项目依赖管理流程处理。

```bash
source /home/taokuijun/.Structure-search/bin/activate
ruff check src tests/unit tests/integration client/src client/tests desktop scripts/*workbench*.py scripts/client_entry.py scripts/prepare_torchsim_ap.py
ruff format --check src tests/unit tests/integration client/src client/tests desktop scripts/*workbench*.py scripts/client_entry.py scripts/prepare_torchsim_ap.py
pyright src client/src desktop scripts/*workbench*.py scripts/client_entry.py scripts/prepare_torchsim_ap.py
bandit -r src/cryoxplorer/agent client/src desktop scripts/*workbench*.py scripts/client_entry.py scripts/prepare_torchsim_ap.py
python -m pytest tests/unit tests/integration -q --cov=cryoxplorer
python -m pytest client/tests -q --cov=cryox_client
python scripts/benchmark_workbench.py --parent /tmp
# 需要同时能导入客户端和计算端。模拟 100 个体系每 5 秒采样一次，单独报告首次合并和缓存查询用时。
python scripts/benchmark_workbench.py --parent /tmp --resource-hours 24
for lock in client/locks/*.txt; do
    pip-audit --disable-pip --no-deps -r "$lock"
done
npm --prefix frontend audit
npm --prefix frontend run build
npm --prefix frontend test
(cd frontend && npx playwright install chromium --only-shell && npm run e2e)
```

可选验证需分别满足条件。

- `CRYOX_PRIVATE_SSH=1 python -m pytest tests/integration/test_agent_ssh.py -q` 需要本机 ssh、sshd、ssh-keygen 和客户端包。使用临时密钥和管道，不访问已有计算账户。
- `CRYOX_REAL_GUI=1` 和 `CRYOX_AGENT_CONFIG` 同时设置时，`frontend/tests/real.spec.ts` 才会启动一个 Si 计算。请在独占测试工作区、已准备 AP、buildcell、MACE 的计算节点运行，避免在登录节点运行。测试可以额外指定 `CRYOX_WORKBENCH_EXECUTABLE` 来核验 Linux 解压包。已分配兼容 GPU 并准备好 CUDA 运行库时，加设 `CRYOX_REAL_CUDA=1` 验证 Symmetrix GPU 计算。
- 已安装本地计算端的 Linux 上，运行 `CRYOX_STORAGE_GUI=1 npm --prefix frontend run e2e -- storage.spec.ts`。该用例使用临时目录和测试计算程序，验证授权、提交、复制路径、文件预览、下载、三维查看和恢复登记。
- `history.spec.ts` 的节点提示用例模拟 Slurm 探测响应。设置 `CRYOX_GPU_PROFILE` 为已登记的 CUDA 生成任务别名，可验证真实配置和适配器预检。两个用例都不申请计算资源。
- `CRYOX_TRAJECTORY_RUN` 和 `CRYOX_AGENT_CONFIG` 同时设置时，`history.spec.ts` 读取已授权历史根内带未收敛轨迹的 Si 运行，检查只读登记和图表。可设置 `CRYOX_INVALID_RUN`，传入由于 RES 缺少收敛标记而失败的运行目录，验证排名排除和失败原因。设置 `CRYOX_MIXED_RUN` 可检查含一个已收敛和一个未收敛 Si 候选的历史运行。该用例导出结构并冻结下一阶段输入，不提交新作业。`CRYOX_UI_SCALE=1` 启用 100 个体系共 10 万条模拟记录的浏览器测试。不要向测试传入私钥或认证信息。
- `.github/workflows/ci.yml` 分别运行静态检查、核心回归、客户端测试和打包后浏览器测试。Windows 任务直接使用解压包中的解释器启动 API 和浏览器测试，还在含中文与空格的路径解压桌面包，调用 EXE 的 `--self-test` 验证真实窗口。真实 GPU、集群排队及交互认证仍需对应站点验证。

### 构建离线包

在 Linux x86-64、Python 3.12 环境运行。一次构建需要联网取得已锁定的包，也可在本地提供完全匹配的 npm 和 pip 缓存。构建脚本在临时目录中准备打包依赖，打包结束后清理临时环境。

```bash
source /home/taokuijun/.Structure-search/bin/activate
npm --prefix frontend ci --ignore-scripts
mkdir -p .local-build/win/wheels
python -m pip download --no-deps --only-binary=:all: --require-hashes \
    --platform win_amd64 --python-version 314 --implementation cp --abi cp314 \
    -r client/locks/windows-cp314-amd64.txt -d .local-build/win/wheels
curl -fL https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip \
    -o .local-build/win/runtime.zip
python desktop/fetch.py .local-build/win/desktop
bash scripts/build_workbench.sh .local-build/win/runtime.zip .local-build/win/wheels .local-build/win/desktop
(cd dist && sha256sum --check SHA256SUMS)
```

第三个参数是已下载并核对过的桌面依赖目录。省略第三个参数会跳过 Windows 桌面包的构建。仅构建 Linux 包与三个 wheel 时使用 `bash scripts/build_workbench.sh`。Windows 采用 [CPython 3.14.11 官方归档](https://www.python.org/downloads/release/python-31411/) 的 [嵌入式运行时](https://docs.python.org/3/using/windows.html#the-embeddable-package)，脚本校验归档哈希、锁定轮子哈希和关键文件。更换解释器版本时一起修改运行时摘要、ABI、`._pth`、锁文件和 CI。Windows 原生执行通过前，标记为待实机复核的试用包。

Linux 验证可以把前后两次构建分别解压。以下命令的 `previous` 是旧解压目录。若省略 `--previous` 则仅测试同一版本重启。Windows PowerShell 中使用相同脚本并传入解压后的顶层目录。桌面包传含 `CryoXplorer.exe` 的目录，浏览器包传含 `python.exe` 的目录。

```bash
source /home/taokuijun/.Structure-search/bin/activate
mkdir -p .local-build/installed
tar -xzf dist/CryoXplorer-0.1.5-linux-x86_64.tar.gz -C .local-build/installed
current="$PWD/.local-build/installed/CryoXplorer-0.1.5-linux-x86_64"
python scripts/verify_workbench.py "$current" --previous "$previous"
CRYOX_WORKBENCH_EXECUTABLE="$current/CryoXplorer" npm --prefix frontend run e2e
```

版本由根 `pyproject.toml`、`client/pyproject.toml` 和 `external/generators/pyproject.toml` 分别提供。更新客户端时同步 `frontend/package.json` 及锁文件。变更不兼容的协议时同步处理 Agent 与 Client 的 `PROTOCOL`、本机 API 路由、旧版本拒绝写入测试和升级说明。缓存格式变化时要有迁移或可恢复重建路径。审阅 Git 差异、记录测试环境和失败，更新 `CHANGELOG.md`，通过试用后再合并发布。按 `SHA256SUMS` 分发本轮归档和三个 wheel，另附校验文件。不要上传任何实验目录、用户配置、调试日志或受限制模型。

## 从零上手的小练习

1. 先读 `views/Overview.vue` 的模板和 `styles/`，调整卡片的间距，观察两种屏幕宽度。
2. 对照 `api/types.ts` 和 `components/RunTable.vue` 增加一列只读统计，在 `locales/` 写两种语言。
3. 读 `components/seed.ts`，为一行新种子指令先写往返测试，再在 `SeedEditor.vue` 中加入控件。
4. 在浏览器开发者工具里查看 `/experiments/validate` 的返回字段。避免复制请求头。对照 FastAPI 的模型和 Agent 预检理解输入如何冻结。
5. 在演示数据里改变 Top N 和 ΔH，沿着 `views/Analysis.vue`、`cache/`、`EnergyChart.vue` 检查筛选、单位和图表。
6. 最后自己完成一次小修改、测试、记录版本、解压验证和回滚。保留原始数据和旧安装目录。
