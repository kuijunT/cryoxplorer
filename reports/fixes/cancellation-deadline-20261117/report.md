# P0 遗留修复：取消宽限期竞态、进程回收与状态持久化

日期：2026-11-17。项目：`/home/taokuijun/cryoxplorer`。范围：本地执行器取消时间判断及直接相关测试；未开展 P1/P2。

## 1. 结论：已确认的逻辑根因

**根因不是“15秒仍不够”，而是原执行器在某个分支上根本没有等待15秒。**

原 `execute_local.run()` 在每次等待开始时选择 `timeout=15 if cancelled.is_set() else 1`。如果 SIGTERM 恰在已经开始的1秒等待期间到达，取消事件变成True，但正在进行的 wait 不会重启为15秒。旧等待一超时，except 分支仅判断 cancelled=True，立即 SIGKILL worker。因此实际宽限可能只有旧1秒等待的剩余部分，甚至接近零。

这可能抢在 worker 的 AP 监督/回收、`_ingest` 与 `checkpoint(STOPPED)` 之前杀死 worker。顶层仍因自己的取消事件返回130，显示层也可临时显示STOPPED，但实际progress.json没有因此被写成STOPPED。**顶层返回130与子worker完成取消状态持久化是不同事实。**

证据有三层：

1. 源码控制流：旧wait的超时选择在取消之前发生，旧except没有检查真实取消后经过的时间。
2. 实际运行生产执行器分支的虚拟时钟测试：等待起于99.25秒，100.00秒收到取消，100.25秒旧等待结束；旧代码在100.25秒就SIGKILL。正常清理测试与永久不退出测试都能稳定失败，期望截止点为115.00秒。
3. 真子进程端到端测试：只将临时fake AP设为忽略SIGTERM，让现有 `ap.execute` 使用其本来已有的5秒TERM→KILL监督流程；旧父执行器先杀worker，local-execution记录-9。该测试在修复前失败，修复后保持相同等待与关键断言而通过。
[process-state-evidence.json](process-state-evidence.json) 还记录了修复后的AP outcome：5.246979秒后受控SIGKILL，returncode=-9、reason=interrupted，而worker退出130并写出STOPPED。AP的受控强杀不是worker的提前强杀，两种-9不能混淆。

本结论不只依赖-9。没有证据表明历史故障一定发生在某一具体fsync、锁或文件读操作中；也没有必要把它归因于机器负载。截止时间判断本身可证实错误；正常清理只要超过剩余的短等待就有风险。当前修复前原全集恰好通过，说明旧测试的触发概率依赖时序，不推翻确定性回归。

## 2. 修复前复现与证据

原P0交付结果：420项，415 passed、1 failed、4 skipped；失败为
`tests/unit/test_execution.py::test_local_executor_forwards_cancellation_and_reaps_ap_children`。

本次先在未修改业务代码时执行：

- 原单用例：1 passed，4.06秒。
- 原执行模块：4 passed，7.15秒。
- 原P0全量脚本：416 passed、4 skipped，310.52秒，1条既有负向组成测试警告。此次未随机触发历史失败。
- 新增3项回归在旧实现上：**3 failed，4.28秒**，包含上述两个虚拟时钟参数与真实fake-AP子进程场景。

证据文件见本目录 `before-*` 日志。先前P0报告不改写，本报告追加结果而非用新绿结果覆盖旧失败。所有源代码修改均在修复前全集结束后开始，避免前后基线混用磁盘上的不同实现。

## 3. 取消调用链与实际时序

```mermaid
sequenceDiagram
 participant U as 用户/测试
 participant L as execute_local 主线程
 participant T as execute_local.run 等待线程
 participant W as worker/Workflow
 participant A as AP独立进程组
 U->>L: SIGTERM
 L->>L: 记录首次取消deadline；set cancelled
 L->>W: killpg(worker,SIGTERM)
 Note over T: 可能仍处于取消前启动的wait(1)
 W->>W: worker信号handler设置Event
 W->>A: ap.execute轮询发现取消，SIGTERM
 opt AP不响应TERM
 W->>A: 原有5秒后SIGKILL
 end
 W->>W: wait(AP)、exit.json、_ingest、保留未完成.work
 W->>W: checkpoint STOPPED/interrupted
 W-->>T: worker退出130
 T-->>L: wait回收、local-execution.json
 L-->>U: 返回130
 Note over T,W: 修复后只有首次取消deadline到达且worker仍存活才强杀
```

对应源码：`execution.py:execute_local/cancel/run`；`worker.py:main` 的Event信号处理；
`ap.py:execute` 的AP进程组、5秒升级与wait；`workflow.py:_run_formula_locked/_ingest` 的完成产物收集、停止检查与保存；
`records.py:checkpoint/commit_candidate` 的缓存/汇总与候选JSON提交。

重要区别：worker与AP各自有进程组，AP监督层需要机会自行终止并回收AP。提前SIGKILL worker既破坏其状态保存，也可能令独立AP组失去监督。因此不采用“父进程把progress强行改成STOPPED”掩盖清理问题。

## 4. 最小修复

业务修改仅 `src/cryoxplorer/execution.py`：

1. 增加monotonic时钟。
2. 首次取消时记录 `cancel_deadline = time.monotonic() + 15`，重复信号不重新延长deadline。
3. 取消后的后续wait使用剩余宽限；普通运行仍每次wait(1)。
4. TimeoutExpired后，只有当前monotonic时间达到deadline才SIGKILL；取消前旧wait的超时不再成为强杀条件。

**没有增加15秒宽限的数值，没有增加sleep、修改AP的5秒宽限或改变科学参数。** 没有改worker、Workflow、AP、Records、AIRSS/TCSP实现，也没有增加新状态、调度层或恢复协议。

正常任务不触发cancel，执行路径与wait(1)保持一致。正常取消让已有worker清理/提交路径完成；若worker确实一直不退出，仍在取消后15秒强制终止。虚拟时钟同时验证了“正常清理不强杀”与“卡死到deadline确实强杀”，没有以禁用强杀换取通过。

## 5. 回归测试变化

### 新文件 tests/unit/test_cancellation_deadline.py

- `test_cancel_during_running_wait_honors_full_deadline[True]`：取消发生在已有wait中，旧wait超时不能导致SIGKILL，允许正常清理返回130。时间完全由虚拟时钟驱动，无sleep和真实进程。
- `[False]`：worker始终不退出，准确在首次取消后15秒SIGKILL，保留强制清理上限。
- `test_cancel_allows_ap_supervisor_to_escalate_and_save_stop`：真实Python/fake AP进程，AP临时忽略TERM；断言worker退出130、progress STOPPED、已完成1个候选保留，并检查AP PID均不存在。测试的安全清理在全部断言之后，失败时才可能实际清理遗留进程，因此不会用测试自身清理掩盖泄漏。

### 强化原失败用例，原断言保留

`tests/unit/test_execution.py` 原15秒就绪等待、20秒communicate、顶层130、STOPPED、AP PID回收断言不放宽。在其后补充：

- 取消时恰有一个CONVERGED提交，未完成批次/work仍保留。
- 保存第一个候选JSON原始字节，再以正常fake AP恢复。
- 恢复完成3个原目标候选；第一个提交逐字节不变，调用计数显示候选1仅计算一次。
- AP操作顺序为 `search, search, relax, search`，证明未完成候选2按既有协议重放，而非重跑已完成候选1或改写候选身份。

没有改原有fixture、pytest配置、跳过规则、生产模型或历史run。

## 6. 实际验证结果

| 验证 | 通过 | 失败 | 跳过 | stdout耗时/秒 | 证据 |
|---|---:|---:|---:|---:|---|
| 原P0历史全集 | 415 | 1 | 4 | 330.55 | [historical-p0.log](historical-p0.log) |
| 本次修复前单用例 | 1 | 0 | 0 | 4.06 | [before-single.log](before-single.log) |
| 本次修复前执行模块 | 4 | 0 | 0 | 7.15 | [before-module.log](before-module.log) |
| 本次修复前全集 | 416 | 0 | 4 | 310.52 | [before-full.log](before-full.log) |
| 新增回归在旧实现 | 0 | 3 | 0 | 4.28 | [before-new-regressions.log](before-new-regressions.log) |
| 修复后本地/取消 | 7 | 0 | 0 | 14.43 | [after-local.log](after-local.log) |
| 原用例重复1 | 1 | 0 | 0 | 4.26 | [after-repeat-1.log](after-repeat-1.log) |
| 原用例重复2 | 1 | 0 | 0 | 4.43 | [after-repeat-2.log](after-repeat-2.log) |
| 原用例重复3 | 1 | 0 | 0 | 4.05 | [after-repeat-3.log](after-repeat-3.log) |
| Workflow/Records/冻结等 | 128 | 0 | 0 | 276.77 | [after-related.log](after-related.log) |
| 修复后全集1 | 419 | 0 | 4 | 336.39 | [after-full-1.log](after-full-1.log) |
| 修复后全集2 | 419 | 0 | 4 | 319.14 | [after-full-2.log](after-full-2.log) |

新增3项后全集为423项：419 passed、4 skipped、无失败。两轮完整结果与XML均保留；测试重复次数不合并冒充独立覆盖数。


所有计算后端均fake/mock；真实操作仅临时文件、锁、进程与信号，以及小型结构数据处理。4个已有原生integration门槛未开启，不把它们记为真实模型验证通过。warning为既有负向TCSP物种替换测试触发的pymatgen警告，保留记录。

为避免P0完整目录同名测试模块的收集冲突，命令沿用 `--import-mode=importlib`；不改测试发现配置。脚本继续固定三个integration opt-in为0、HF离线和独立/tmp目录。

## 7. 执行命令

公共前缀：

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/home/taokuijun/cryoxplorer/src \
  /home/taokuijun/.Structure-search/bin/python -m pytest ... \
  --import-mode=importlib -q -o cache_dir=/tmp/cryox-cancel-cache
```

- 修复前：原单用例、`tests/unit/test_execution.py`、P0脚本各一次；新增文件在旧代码上完整执行一次。
- 修复后：`tests/unit/test_execution.py tests/unit/test_cancellation_deadline.py`（7项）；原失败用例重复3次。
- 相关回归：`test_workflow.py test_records.py test_output_layout.py test_generator_workflow.py test_tcsp_export.py test_p0_contracts.py test_slurm_workflow.py`，均位于 `tests/unit/`。
- 完整回归：下面命令连续两次，每次脚本创建不同的临时目录。

```bash
P0_PYTHON=/home/taokuijun/.Structure-search/bin/python \
  reports/testing/p0-baseline-20261116/run_p0.sh
```

日志、JUnit、环境/源文件快照及最终哈希核查结果保存在本修复目录。单用例与相关回归重复执行数量不相加冒充独立全量覆盖数。

## 8. 边界与进入P1的判断

**已达到当前P0 fake/mock回归门槛，可进入P1 Generator解耦阶段。** 原用例连续3次、相关128项、两轮完整423项上下文均无失败；旧实现上的确定性3项失败已转为通过。该结论只针对本地受管理进程、已有协议和测试环境，不代表真实模型、Slurm或生产文件系统已验收。

本次保障的是正常的受管理取消与AP监督层升级，**不是承诺任意SIGKILL、断电、内核不可中断I/O或外部强杀后仍能主动写入STOPPED**。对确实卡住超过15秒的worker仍保留强杀；这种故障依赖既有Records和恢复机制，不伪造终态或修改已完成记录。新测试的deadline强杀分支使用虚拟进程，不能据此声称所有任意孙进程强杀均被验证。

真实模型、真实Slurm、生产NFS与DFT没有执行。历史P0暴露的其他架构边界仍由原报告说明；本修复不提前处理Generator输入或混合组成。

## 9. 源码定位与变更保护

- [src/cryoxplorer/execution.py:64 `execute_local`](../../../src/cryoxplorer/execution.py#L64)
- [src/cryoxplorer/execution.py:103 `cancel`](../../../src/cryoxplorer/execution.py#L103)
- [src/cryoxplorer/execution.py:115 `run`](../../../src/cryoxplorer/execution.py#L115)
- [src/cryoxplorer/worker.py:12 `main`](../../../src/cryoxplorer/worker.py#L12)
- [src/cryoxplorer/ap.py:90 `execute`](../../../src/cryoxplorer/ap.py#L90)
- [src/cryoxplorer/workflow.py:242 `_ingest`](../../../src/cryoxplorer/workflow.py#L242)
- [src/cryoxplorer/workflow.py:360 `_run_formula_locked`](../../../src/cryoxplorer/workflow.py#L360)
- [src/cryoxplorer/records.py:162 `commit_candidate`](../../../src/cryoxplorer/records.py#L162)
- [src/cryoxplorer/records.py:310 `checkpoint`](../../../src/cryoxplorer/records.py#L310)
- [tests/unit/test_execution.py:38 `test_local_executor_forwards_cancellation_and_reaps_ap_children`](../../../tests/unit/test_execution.py#L38)
- [tests/unit/test_cancellation_deadline.py:12 `test_cancel_during_running_wait_honors_full_deadline`](../../../tests/unit/test_cancellation_deadline.py#L12)
- [tests/unit/test_cancellation_deadline.py:69 `test_cancel_allows_ap_supervisor_to_escalate_and_save_stop`](../../../tests/unit/test_cancellation_deadline.py#L69)

初始清单中除上述白名单变更外的全部文件SHA-256保持一致，见[preservation-check.json](preservation-check.json)。
两份新增/更新的项目文档是troubleshooting-fixes和module-change-history，已有其他工作树修改不重置、不覆盖；
历史P0报告、模型、run和Records未改动。`initial-worktree.diff`保留本任务前的dirty差异，不将其归入本修复。
