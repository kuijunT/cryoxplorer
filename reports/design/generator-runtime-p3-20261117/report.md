# P3：Generator 资源与可选 Python 环境解耦

日期：2026-11-17；工作根 `/home/taokuijun/cryoxplorer`；起点 HEAD `9bc17e8285cad44e90951e7b562ac83b0bbe42de`。
**本报告的文件/行数差异相对 P3 开始时工作树，不是 Git HEAD**，不会把原有 P0/P1/P2 修改算进 P3。
起点环境/文件哈希：[initial.json](initial.json)。无依赖安装、模型下载、真实科学计算或 Slurm 提交；历史数据不改写。

## 1. 结论与真实能力

默认 AIRSS/TCSP 同环境生成路径保留；新增一个可选 runtime YAML 块。生成线程、设备可见性、环境和超时
与弛豫端分离。可声明有限候选 Adapter 在既有独立 Python 中执行，不要求目标环境安装 CryoXplorer。
Core 校验仍由同一个 preparation finalizer 完成，最后沿用相同 prepared/frozen/Records/恢复。

真实 Core-free 临时 venv、外部进程、子进程树、取消和文件 I/O 已测试；GPU 仅是假 inventory/后端验证。
当前 AIRSS/TCSP 生成仍 CPU-only，不声称已支持 GPU 推理或自动跨环境运行原生 TCSP。

## 2. 原有能力与实际缺口

| 已有能力 | 保留/必要改动 |
| --- | --- |
| CPU logical slots、local worker、Slurm arrays/status/retries | 保留实现；资源预算增加 generation/relaxation 的最大值。 |
| AP session、TERM→5s KILL、外层首次取消15s deadline | 保留；仅为外部生成增加组内孤儿回收和有界 post-KILL wait。 |
| frozen checkpoint、资源/工件哈希、intent、终态 JSON | 保留原实现和 schema 3/4；不增加恢复数据库或阶段状态机。 |
| generation.worker 验证并发布 prepared.json | 提取同一 write_prepared finalizer，供默认/外部结果共用。 |
| 原生成环境/超时沿用 RelaxationConfig、解释器固定 sys.executable | 增加独立生成环境及可选解释器，不重写算法。 |
| leader 退出后，旧 AP 循环不再处理仍存活的后代 | 外部路径暂设 Linux subreaper，按自有 PGID 清理并 waitpid 回收。 |
| 外部环境无法直接 python -m Core.worker | stdlib-only bridge + Core 受监督 finalizer；无需在外部安装 Core。 |

## 3. 参考决策

正式修改前保存 [decisions.md](decisions.md)，含源码证据、需求对照、风险、最小方案与拒绝理由。

| 参考 | 实际查阅 | 最终选择 |
| --- | --- | --- |
| [quacc](https://quantum-accelerators.github.io/quacc/about/faq.html) | 官方可选依赖说明及 pyproject 结构 | 保留既有 optional TCSP；不新增 quacc、配置框架或 decorator。 |
| [Submitit local](https://github.com/facebookincubator/submitit/blob/main/submitit/local/local.py) / [Slurm](https://github.com/facebookincubator/submitit/blob/main/submitit/slurm/slurm.py) | signal forwarding、argv/env/log、CPU/GPU/python 字段 | 借鉴显式边界校验；不替换 executor，不采用 pickle/remote job 协议。 |
| [Custodian](https://github.com/materialsproject/custodian/blob/master/src/custodian/custodian.py) | 非零退出、终止和独立 checkpoint 设计 | 保留现有异常分类/人工 resume；拒绝第二套纠错、重试及 checkpoint。 |
| [ASE](https://gitlab.com/ase/ase/-/blob/master/ase/calculators/genericfileio.py) | Web 只返回 Loading；实际读取本机 ASE 3.26.0 BaseProfile.run | 复用原 CELL/argv/cwd/files 设计，保持现有 ASE 导出，不要求 Generator 是 Calculator。 |
| [atomate2](https://materialsproject.github.io/atomate2/) | 只读官方高层 jobs/flows/results 概览，未声称完整源码审计 | 仅确认职责划分；不引入 jobflow、数据库、DAG 或新调度器。 |

访问日期为 2026-11-17，上游 main/master 页面不是固定 commit 克隆。未复制第三方代码，未安装这些框架；
标准库和现有模块足够，新增必需/可选依赖均为 **0**。

## 4. 前后架构与合同

```mermaid
flowchart TD
    OLD[原 prepare] --> CP[固定 Core Python + RelaxationConfig 环境/超时]
    CP --> P[prepared.json / frozen]
    P --> R[原 AP Relax / Records]
```

```mermaid
flowchart TD
    C[原配置loader + 可选runtime] --> D[Registry: 协议/设备能力/可选外部模块]
    D --> W[原 Workflow + freeze]
    W --> AP[同一个 AP supervisor]
    AP --> DEFAULT[默认 Core generation.worker]
    AP --> EX[可选外部Python -I / stdlib bridge]
    EX --> IPC[临时version-1 JSON + CELL]
    IPC --> CORE[同一AP监督的Core worker --external-result]
    CORE --> PREP[同一write_prepared / prepared.json]
    DEFAULT --> PREP
    PREP --> F[原 frozen promotion / 批次]
    F --> RELAX[原AP Relax独立资源]
    F --> REC[原Records / schema3或4 / resume]
    RELAX --> REC
```

用户合同见 [generator-runtime.md](../../../docs/generator-runtime.md)。一个可选 runtime 块，共7个可选用户字段：
omp_threads、mkl_threads、device、cuda_visible_devices、env、python、timeout。无额外 CLI flags，旧命令不必改变。
算法参数仍归 Adapter，runtime 在标准 loader/registry 边界移除，不传入科学配置。

设备默认 CPU；当前 CPU-only Adapter 的显式 CUDA 请求拒绝。GPU-capable Adapter 必须实际兑现设备声明并读取
CRYOX_GENERATOR_DEVICE；框架不自动移动模型 tensor。GPU inventory 检查不等于可执行真实 CUDA 模型。
单显式 GPU 可见设备不得超出继承分配；Local 任一阶段 CUDA 则 workers=1，Slurm 申请正数 GPU gres。
CPU预算取两个顺序阶段最大值，不按阶段相加；logical threads 不等于物理核心，也不承诺 GPU 独占。
AIRSS combined seed/search 保留原资源耦合，拒绝非空独立 runtime；纯 build-only 可独立配置。

解释器预检实际运行 python -I，保存 executable/prefix/version 和 binary/bridge SHA；不 resolve 掉 venv symlink。
执行时 Core 的 PYTHONPATH/PYTHONHOME/环境前缀不泄漏；外部 binary 目录进入 PATH。桥接只导入标准库和声明的
外部 Adapter，交付现有候选协议。Core 最终校验与哈希仍是唯一可信冻结入口。request/result 文件是临时 IPC，
不是第二套 checkpoint。外部仅采样；Core finalizer 另外受现有 candidate_timeout 与总时间预算约束。

外层15s、原内层5s保持不变；外部孤儿回收使用相同 PGID，post-KILL 最多额外1s后仍未回收则报错。
正常 leader 退出也清理后代。进程组外 daemon、同进程多线程并行 AP supervisor 不在支持合同；现有独立 worker
执行模型满足该约束。完整 frozen 后不重新生成；未形成 Core checkpoint 时可重新准备，不承诺模型内部步级恢复。

## 5. 每个文件与必要性

- runtime.py：一处配置/环境/CPU-GPU预算/解释器指纹/IPC校验，无运行管理器类。放入 relaxation 会重新耦合职责。
- bridge.py：唯一 stdlib-only 外部入口；不能合并进 Core worker，否则目标环境又需 Core 依赖。67行，无调度/优化/提交。
- registry/config：扩展已有入口，devices/external_adapter 是静态可选元数据；algorithm_config 保持原参数透传和对象合同。
- ap.py：已有进程 owner 承担 TERM、KILL、subreaper/waitpid；不另建进程管理层。新 finalize operation 仍是准备子进程。
- generation.worker/frozen：同一个 prepared finalizer、同一检查点；增加可选外部调用后受监督验证，不复制事务。
- execution/slurm：只修改资源预算/环境预选；不改 CPU slot 算法、调度器和 P0 cancellation wait。
- workflow：新run preflight和runtime指纹检查，纯生成auto-threads忽略无关relaxation CUDA；不重写主循环。
- 两个新测试模块/standalone fake fixture：分别证明资源合同和真正独立解释器、异常/回收/恢复，不仅检查字段存在。
- conftest：扩展既有临时fixture可选runtime/config参数；旧测试调用默认值不变。
- 产品文档：说明新接口、边界、故障证据；独立报告和补丁让此次变更可审查。

以下逐文件增减只统计源码、测试和产品文档/README；生成的报告、日志、XML、JSON、CSV和补丁不计入代码成本。
数据来自对 P3 起点逐文件 git diff --no-index --numstat。没有计入此前未提交修改。

| 文件 | 类型 | 新增行 | 删除行 |
| --- | --- | ---: | ---: |
| `README.md` | 修改 | +1 | −0 |
| `docs/architecture-evolution.md` | 修改 | +17 | −0 |
| `docs/generator-contract.md` | 修改 | +9 | −0 |
| `docs/generator-runtime.md` | 新增 | +145 | −0 |
| `docs/installation.md` | 修改 | +9 | −0 |
| `docs/module-change-history.md` | 修改 | +14 | −0 |
| `docs/task-contract.md` | 修改 | +7 | −0 |
| `docs/troubleshooting-fixes.md` | 修改 | +13 | −0 |
| `docs/usage.md` | 修改 | +1 | −0 |
| `src/cryoxplorer/ap.py` | 修改 | +92 | −10 |
| `src/cryoxplorer/config/generators.py` | 修改 | +8 | −1 |
| `src/cryoxplorer/execution.py` | 修改 | +8 | −3 |
| `src/cryoxplorer/generation/bridge.py` | 新增 | +67 | −0 |
| `src/cryoxplorer/generation/frozen.py` | 修改 | +9 | −0 |
| `src/cryoxplorer/generation/registry.py` | 修改 | +12 | −4 |
| `src/cryoxplorer/generation/runtime.py` | 新增 | +195 | −0 |
| `src/cryoxplorer/generation/worker.py` | 修改 | +15 | −4 |
| `src/cryoxplorer/slurm/execution.py` | 修改 | +6 | −2 |
| `src/cryoxplorer/workflow.py` | 修改 | +9 | −2 |
| `tests/fixtures/generators/isolated_sampler.py` | 新增 | +50 | −0 |
| `tests/unit/conftest.py` | 修改 | +3 | −2 |
| `tests/unit/test_external_generator.py` | 新增 | +278 | −0 |
| `tests/unit/test_generation_runtime.py` | 新增 | +139 | −0 |

| 分类 | 文件数 | 新增文件 | 新增行 | 删除行 | 净增行 |
| --- | ---: | ---: | ---: | ---: | ---: |
| docs | 9 | 1 | +216 | −0 | +216 |
| business | 10 | 2 | +421 | −26 | +395 |
| tests | 4 | 3 | +470 | −2 | +468 |

机器可读 [changes.csv](changes.csv) / [changes.json](changes.json)；[完整P3-only补丁](P3.patch)。

## 6. 实际测试与覆盖

| 阶段 | 结果 |
| --- | --- |
| 改动前相关基线 | 30 passed，17.82s。 |
| 资源/旧配置/P0取消初步 | 41 passed，8.72s。 |
| 共享finalizer/default路径回归 | 31 passed，19.39s。 |
| 初次真实Core-free外部环境专项 | 11 passed，24.34s。 |
| 受监督Core校验及原取消 | 35 passed，39.91s。 |
| 四种设备组合等扩展专项 | 59 passed，85.17s。 |
| 最终CPUslot/finalizer取消专项 | 52 passed，71.04s。 |
| 最终资源/外部环境/P0取消专项 | 50 passed，60.72s。 |
| P0/P1/P2/P3完整回归 | **551 passed、4 skipped、0 failed；555项，475.85s**。 |
| 独立取消/恢复复测 | **25 passed，67.19s**，包括真实外部进程树、Core校验取消及P0/P2恢复。 |

专项互相重叠，不可相加。历史 P2 基线508项（504通过/4跳过）；本次新增47项，未新增skip/xfail。
四个原有 native opt-in 跳过原样保留，两个warning为原有CIF坐标取整/错误物种替换回归，不冒充通过。

| 覆盖点 | 验证等级/证据 |
| --- | --- |
| 真正独立Python、没有Core安装 | pytest创建临时venv（with_pip=False），实际probe/import spec；外部audit确认prefix不同且Core不可见。 |
| 默认与外部交付合同 | 相同candidate IDs、实际组成/状态及同一prepared/frozen/Records；不是假设跨ASE版本字节一致。 |
| 解释器路径/权限/错误程序 | 缺失、无X权限、可执行但非Python、未声明external Adapter均明确拒绝。 |
| CPU绑核/线程 | 实际Local任务的外部进程affinity及OMP/MKL值；不只mock配置。 |
| GPU+CPU、CPU+GPU、GPU+GPU顺序复用 | fake inventory和fake AP；实际进程记录环境/CLI device，不是CUDA推理验收。 |
| Local/Slurm | CPU预算不足、GPU并行拒绝、正数gres/max线程dry-run；无真实sbatch。 |
| 正常、依赖缺失、异常退出、启动失败、超时 | 真实外部解释器/异常、fake OSError；进度FAILED、无伪候选；generation.log保留诊断。 |
| SIGTERM不响应/子进程/leader退出孤儿 | 实际PID组、5s升级、waitpid后ProcessLookupError，外层STOPPED/130及恢复。 |
| Core finalizer取消 | 临时hook在校验子进程同步ready后阻塞，SIGTERM后被回收、保存STOPPED，恢复成功。 |
| 完整冻结、损坏/资源变化 | 生成调用次数不增加、已提交JSON不覆盖；Python/bridge或CELL/resource变更拒绝。 |
| 原AIRSS/TCSP/P2数据/Records/Matching | 全集回归，科学模块与schema文件哈希保护。 |

复现：

```bash
P0_PYTHON=/path/to/existing/python bash reports/testing/p0-baseline-20261116/run_p0.sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m pytest \
  tests/unit/test_external_generator.py tests/unit/test_generation_runtime.py \
  tests/unit/test_cancellation_deadline.py --import-mode=importlib -q \
  --basetemp=/tmp/cryox-p3-repeat -o cache_dir=/tmp/cryox-p3-cache
```

## 7. 新增成本与反过度设计审查

新增业务文件仅2个，未新增类或依赖。Registry仅扩展现有描述符的两个能力字段。普通用户新增必填项为0，
显式 opt-in 最多理解一个runtime块。外部Adapter模块需用户在目标环境自行准备，Core不会自动创建/安装环境。
测试中的临时venv和拷贝fake源文件仅为隔离验证，不是运行时环境安装器，也没有pip/联网下载。

- 默认执行：不增加准备进程数量。独立env字典、预算计算为常量开销。
- 外部执行：每run多一次轻量解释器预检；每task为外部采样+Core验证两个顺序进程（默认路径一个），无每候选新进程。
- I/O：多两份小型JSON IPC；保留一个prepared checkpoint。资源边界有顺序哈希读取，O(声明资源总字节数)；
  Core结构验证为O(候选总原子数/文件字节数)。Python/bridge指纹验证有相应文件读取。
- 没有真实模型性能基准；全测试集时间变化包含47个新增测试，不能解释为推理性能损失。
- 没有新的GPU租约/调度器、RPC、pickle框架、数据库、Checkpoint、自动重试或Model下载器。
- subreaper/waitpid只扩展已有AP supervisor，明确解决已验证的leader退出孤儿问题；不采用别的框架流程。
- 完整环境/包版本并未锁定；权重、模板及必要适配器文件应通过既有resource_files声明。

P4接入主要增加轻量Core Adapter、注册信息和外部算法Adapter模块/资源YAML；不需修改Workflow、Records、
AP或Slurm。真实模型设备API、权重、依赖/许可证及模型特定CELL导出仍需单独验证，不能由可见GPU推导成功。

## 8. 保护项与验收边界

[保护证据](preservation.json)：Records、Task/Candidate模型、AIRSS/TCSP科学算法、共享导出、RelaxationConfig、
Slurm scheduler/status、原取消/执行测试和依赖声明保持哈希一致；CPU slots、cancel及15s wait/deadline AST不变。
所有旧工作树修改保留，历史结构/记录/模型/分析结果不改写；没有schema迁移。

真实独立Python、文件交换、进程树已验收；**真实GPU、模型推理、生产Slurm/NFS没有验收**。
默认同环境、可选外部Python和统一恢复已完成。全部验收门槛通过：**555项，551通过、4跳过、0失败；额外25项取消/恢复通过**。
临时venv真实独立于Core的包环境，但使用相同CPython 3.12基础版本；未实测Python 3.10/3.11目标，不能据语法和预检推断跨版本科学栈兼容。

- [全量日志](logs/full-pytest.log) / [JUnit](logs/full-results.xml)
- [额外恢复日志](logs/recovery-repeat.log) / [JUnit](logs/recovery-repeat.xml)
- [按模块统计](coverage-results.csv) / [真实外部解释器prefix与Core不可见证据](real-external-python-evidence.json)
- [结果摘要](results.json) / [源码函数行号](source-locations.json) / [仅P3补丁](P3.patch)

P3相对起点共23个产品源码/测试/文档文件：新增6、修改17；新增1107行、删除28行、净增1079行。
其中业务+421/−26，测试+470/−2，产品文档+216/−0。报告/原始证据另存，不计为业务代码；无新增依赖。
原有工作树、科学算法、Records/Task模型及历史结果保留。可以进入P4单独开展模型Adapter和真实环境验收。

