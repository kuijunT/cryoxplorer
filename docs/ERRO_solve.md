# AIRSS Benchmark 错误定位与解决记录

## Symmetrix 并行 shard 共用缓存导致单候选静默缺失

### 1. 错误摘要

L1 三后端测试计划 `dcfa176b8cafb0fd` 的 Symmetrix array 作业 `554717` 共 40 个 shard。作业结束后，
6 个 shard 各缺少 1 个结果，涉及 BePd2 的 array index 2、6、7，以及 Li2CuSn 的 index 20、25、29。
这些任务中的 AP 返回码为 0，因此不是普通进程失败；其余 34 个 shard 均完整完成。

### 2. 原因与修复

并行 worker 原先共用：

```text
/home/taokuijun/.cache/airsspy/symmetrix
```

现场存在并发缓存写入及 `.nfs*` 残留。Symmetrix/AP 会在该目录生成和替换中间缓存，多任务同时操作时会发生
竞争，导致个别候选未发布结果而 AP 仍正常退出。

`build_relaxation_environment()` 现为每个 Slurm array element 设置独立缓存：

```text
AIRSSPY_SYMMETRIX_CACHE=<base>/<array_job_id>_<task_id>
```

非 array 环境仍使用原基础目录，不改变本地串行行为。

### 3. 验证结果

- runner 单元测试覆盖 array 独立缓存路径；全套单元测试 `61 passed`；
- 只重试上述 6 个缺失 task，作业 `554757` 全部成功；
- 重试实际使用 `554757_2`、`554757_6`、`554757_7`、`554757_20`、`554757_25`、`554757_29`
  六个隔离缓存目录；
- 最终 Symmetrix 200/200，torch-sim 200/200，ASE 200/200；提交均排除 cn07。

---

## cn07 上 torch-sim relaxation 长时间卡滞

### 1. 错误摘要

三后端 pilot 计划 `353a96bfde4dddf5` 的 torch-sim array 作业 `554611` 使用 3 CPU、
`OMP_NUM_THREADS=3`、`batch_size=4` 和 `shard_size=10`。14/15 个 shard 正常完成，但 array index 4
在 `cn07` 上运行约 38 分钟仍未产生结果：

```text
formula=MgCuSn shard=5/5 range=40:50
outputs=0/10
```

该任务墙钟时间超过 30 分钟时，累计 CPU 只有约 1 分 26 秒，内存约 820 MB，没有 OOM、超时或 AP 错误输出。

### 2. 隔离诊断

将原 shard 的 10 个候选复制到隔离结构库，以 `shard_size=1`、`batch_size=1` 提交 10 个独立任务：

| 节点 | Array index | 结果 |
|---|---|---|
| cn05 | 0–3 | 26–45 秒内完成 |
| cn07 | 4–9 | 全部卡滞，无结果 |

取消 cn07 上的 6 个任务后，使用完全相同的候选和参数、仅增加 `--exclude=cn07` 重试：

| 节点 | 任务数 | 耗时 | 结果 |
|---|---:|---:|---|
| cn05 | 4 | 23–32 秒 | 4/4 成功 |
| cn06 | 2 | 28–42 秒 | 2/2 成功 |

这排除了候选结构、MACE 模型、batch 组合和项目 runner 作为直接原因。

### 3. 节点探针

在 `cn05`、`cn06`、`cn07` 上运行相同的只读探针。三个节点均为 AMD EPYC 9654、192 CPU、同一内核，
均无 NVIDIA 设备，并能读取同一模型文件及 SHA-256：

```text
01bfe22100139f424713cf921144e5509cbe353d67aa9fa1be9c6e1e0ed35845
```

关键差异为：

| 节点 | import torch | import torch_sim |
|---|---:|---:|
| cn05 | 1.410 秒 | 4.448 秒 |
| cn06 | 1.527 秒 | 4.778 秒 |
| cn07 | 超过 15 秒，timeout 124 | 超过 20 秒，timeout 124 |

独立诊断作业 `554649` 固定在 cn07，结果相同：任务本身正常结束，但两个 import 均被探针 timeout 终止。
因此异常发生在 PyTorch/动态库/节点运行时初始化层，早于 AIRSS、候选读取、模型加载和 FIRE 优化。
项目侧不能进一步区分 cn07 的动态链接器、共享文件系统、线程运行时或系统状态；这部分需要集群管理员检查。

### 4. 项目修复

`airss-slurm submit` 和 `airss-slurm retry` 新增：

```text
--exclude NODELIST
```

该值传递为：

```text
sbatch --exclude=<nodes>
```

这是提交级资源约束，不进入不可变 `plan.json`；完整命令保存在：

```text
reports/slurm/<plan_id>/submissions/*.json
```

任务 stdout 继续记录实际执行节点，例如：

```text
AIRSS task start: ... host=cn05 phase=relaxation backend=torch_sim
```

同时新增 `--omp-threads BACKEND=N`，确保计划中的线程数与 Slurm CPU 分配一致。本次主计划使用 3 CPU 和
`OMP_NUM_THREADS=3`，避免之前分配 3 CPU、实际只使用 1 个 OpenMP 线程的问题。

### 5. 修复验证

- 新增 scheduler 回归测试，验证 `--exclude=cn07,cn09` 被写入 `sbatch` 命令；
- CLI dry-run 测试验证 `--exclude=cn07` 可见；
- OMP backend override 新增 plan/CLI 回归测试；
- 全套单元测试：`61 passed`；
- 诊断计划 `2a04b4dedfe65a1e`：10/10 单结构成功；
- 主计划恢复作业 `554648` 明确记录 `--exclude=cn07`，在 cn05 完成缺失 shard，输出 10/10。

### 6. 运维结论

在管理员确认 cn07 恢复前，相关任务应显式使用：

```bash
airss-slurm submit <plan_dir> ... --exclude cn07
airss-slurm retry <plan_dir> ... --exclude cn07
```

该参数不是全局永久黑名单；节点修复后可停止传入。submission JSON 与任务 stdout 共同提供“提交时排除列表”
和“实际运行节点”的可追溯证据。

---

## Slurm job array 的 generation 任务返回成功但生成零个候选

### 1. 错误摘要

pilot 计划 `7110bba12a1dae4b` 的 generation array 作业 `547809` 包含三个任务：

| Array task | 化学式 | 节点 | 结果 |
|---|---|---|---|
| 0 | Al3Pd2 | cn05 | 成功生成5个候选 |
| 1 | LaDy | cn05 | 成功生成5个候选 |
| 2 | Sr4Ir | cn03 | AP 返回0，但生成0个候选 |

Sr4Ir 日志为：

```text
AIRSS task start: job=547809 array=2 host=cn03 phase=generation
error: Sr4Ir 生成失败：计划生成 5 个结构，实际生成 0 个。
```

Slurm 将 `547809_2` 记录为 `FAILED (ExitCode 1:0)`，运行时间只有4秒。失败 staging 中只有
`Sr4Ir.cell`，`generation/` 和 `generation-orig/` 为空。

### 2. 错误原因

该错误不是 Sr4Ir、seed、cn03 或 buildcell 本身导致的，而是 **AIRSSpy 0.1.4 在 Slurm job array
特定元素上解析错误的剩余运行时间**。

完整因果链如下：

1. Slurm job array 的一个元素会复用 array 主 Job ID。在原作业中，task 2 的环境变量为：

   ```text
   SLURM_ARRAY_JOB_ID=547809
   SLURM_ARRAY_TASK_ID=2
   SLURM_JOB_ID=547809
   ```

   前两个 task 的 `SLURM_JOB_ID` 则分别是 `547810` 和 `547811`。

2. AIRSSpy 使用 `SLURM_JOB_ID` 执行：

   ```text
   scontrol show jobid=547809
   ```

   对 array 主 ID 的查询可能返回多个 array element 记录。

3. AIRSSpy 将 `scontrol` 输出中的键值对不断写入同一个字典，没有按 array task 分开解析。
   因此 task 2 最终保留的并不是自己的记录，而是另一个已结束 task 的 `JobId` 和 `EndTime`。

4. AIRSSpy 根据这个已过期的 `EndTime` 计算出：

   ```text
   remaining_seconds=0
   ```

   或在稍后检查时得到负数。

5. `ap run search` 默认保留300秒 walltime buffer。它认为作业剩余时间不足，于是在调用
   buildcell 之前结束生成循环。

6. AP 将这种“因剩余时间不足而停止”视为正常结束，所以返回码仍为0，却没有产生任何候选文件。

7. AIRSS Benchmark 随后执行候选数量完整性检查，发现应有5个而实际为0，因此正确地将
   worker 置为失败。

简化后的错误链是：

```text
array 主 ID 元素
  -> AIRSSpy 查询非精确 Job ID
  -> 多个 scontrol 记录被覆盖到一个字典
  -> 读到已结束 task 的 EndTime
  -> remaining_seconds 为 0 或负数
  -> AP 未调用 buildcell 就正常退出
  -> AP 返回 0，候选数为 0
  -> 项目完整性检查报错
```

### 3. 错误定位过程

#### 3.1 检查原始作业

- `547809_0` 和 `547809_1` 各生成5个候选。
- `547809_2` 的 staging 只有 seed，说明失败发生在原子发布之前。
- Slurm 没有记录 OOM 或 TIMEOUT，失败任务只运行4秒。

#### 3.2 检查 cn03 环境

`cn03` 上可正常找到：

```text
/home/taokuijun/.Structure-search/bin/ap
/opt/ohpc/pub/userlibs/airss/233c9/buildcell
airsspy, version 0.1.4
```

显式使用 `--walltime-buffer 0` 时，Sr4Ir 在 cn03 上成功生成5个候选，证明化学式、seed、节点
和 buildcell 可以正常工作。

#### 3.3 受控 array 复现

诊断作业 `547865` 在同一个 array 中对三个 task 各生成1个 Sr4Ir：

| Task | `SLURM_JOB_ID` | AIRSSpy 解析的 JobId | 剩余时间 | 生成数 | 结果 |
|---|---:|---:|---:|---:|---|
| 0 | 547866 | 547866 | 598秒 | 1 | COMPLETED |
| 1 | 547867 | 547867 | 598秒 | 1 | COMPLETED |
| 2 | 547865 | 547866 | 0秒 | 0 | FAILED |

这组对照将错误缩小到“array 主 ID task 的 AIRSSpy scheduler 解析”。三个任务使用同一化学式、
同一 seed、同一候选数和同一资源配置，因此节点、化学组成和随机结构生成均不能解释稳定的 task 2 失败。

#### 3.4 验证 buffer=0 不是完整修复

诊断作业 `547874` 在 generation 命令中加入 `--walltime-buffer 0`。task 2 仍然失败，因为 AP 实际
检查时，错误记录的 EndTime 已过期，剩余时间已经变为负数。

因此根本解法必须让 AIRSSpy 查询正确的 array element，不能仅调整 buffer。

### 4. 解决方法

#### 4.1 项目修复

AIRSS Benchmark 在调用 AP 前复制当前环境。当存在 array 环境变量时，仅修改 AP 子进程的：

```python
SLURM_JOB_ID = f"{SLURM_ARRAY_JOB_ID}_{SLURM_ARRAY_TASK_ID}"
```

例如：

```text
SLURM_ARRAY_JOB_ID=547878
SLURM_ARRAY_TASK_ID=2
SLURM_JOB_ID=547878_2
```

`scontrol show jobid=547878_2` 只返回 task 2 的记录，AIRSSpy 因而获得正确的 `EndTime` 和剩余时间。

该修复只作用于 AP 子进程，不修改 worker 本身的 Slurm 环境，也不改变候选数、seed、随机参数
或任何科学设置。

generation 命令同时传入 `--walltime-buffer 0`，用于避免 build-only 任务在边界时间提前退出。
这不是根因修复，只是附加保护；根因修复是传递精确的 array element ID。

#### 4.2 诊断信息改进

如果 AP 返回0但候选数不足，generation 错误会附加非空 AP 标准输出，便于以后区分：

- scheduler 提前停止；
- buildcell 子进程失败；
- 超时；
- 生成数量不足。

#### 4.3 上游修复建议

AIRSSpy 本身应在 Slurm array 环境中优先构造：

```text
<SLURM_ARRAY_JOB_ID>_<SLURM_ARRAY_TASK_ID>
```

并确保 `scontrol` 返回多个 job 记录时不会将不同任务的字段静默覆盖。

### 5. 修复验证

#### 5.1 单元测试

```text
46 passed in 1.94s
```

新增回归测试验证：

```text
SLURM_JOB_ID=547874
SLURM_ARRAY_JOB_ID=547874
SLURM_ARRAY_TASK_ID=2
```

传递给 AP 的子进程环境为：

```text
SLURM_JOB_ID=547874_2
```

#### 5.2 真实 Slurm array

修复验证作业 `547878` 的三个 task 全部成功：

| Task | 生成数 | Slurm 结果 |
|---|---:|---|
| 0 | 1 | COMPLETED, ExitCode 0:0 |
| 1 | 1 | COMPLETED, ExitCode 0:0 |
| 2 | 1 | COMPLETED, ExitCode 0:0 |

这证明修复已覆盖会复用 array 主 ID 的 task 2。

#### 5.3 原 pilot 计划恢复

恢复作业 `547883` 仅重跑 Sr4Ir：

- 原失败 staging 已保留至
  `data/airss_structures-pilot/.failed/7110bba12a1dae4b/generation/Sr4Ir/Sr4Ir-job-547809`；
- Sr4Ir 成功生成并原子发布5个候选；
- 计划当前状态为 `generation: SUCCEEDED=3`；
- `relaxation:torch_sim` 状态为 `PLANNED=3`。

### 6. 结论

该错误已完成可重复的定位、代码修复、单元测试、真实 Slurm array 验证和失败任务恢复。
当前 generation pilot 已完成，可以进入 CPU torch-sim relaxation pilot。

---

## CPU torch-sim relaxation 全部因 MACE 模型下载失败

### 1. 错误摘要

pilot 计划 `7110bba12a1dae4b` 的 relaxation array 作业 `548016` 中，Al3Pd2、LaDy 和 Sr4Ir
三个 torch-sim 任务全部失败，每个任务都缺少5个预期 `.res` 文件。

三份 `ap.log` 的核心错误完全相同：

```text
Downloading MACE model from
https://github.com/ACEsuit/mace-mp/releases/download/mace_mpa_0/mace-mpa-0-medium.model
ConnectionRefusedError: [Errno 111] Connection refused
RuntimeError: Model download failed and no local model found
```

### 2. 错误原因

原计划使用的 calculator 是：

```text
torch-sim:mace:medium-mpa-0
```

该值是 MACE 模型别名，不是本地文件路径。AIRSSpy/torch-sim 加载它时会调用 MACE：

1. 先查找 `/home/taokuijun/.cache/mace/macempa0mediummodel`；
2. 原运行时该缓存目录为空；
3. MACE 因此尝试从 GitHub release 下载约76 MB 的 MACE-MPA-0 medium 模型；
4. `cn04` 计算节点不允许访问外网，HTTPS 连接被拒绝；
5. 模型在候选结构读取后、实际能量/力计算前加载失败，所以三个任务都产生0个结果。

简化错误链：

```text
calculator 使用模型别名
  -> 本地 MACE 缓存为空
  -> 计算节点尝试访问 GitHub
  -> 计算节点无外网，连接被拒绝
  -> MACE 模型加载失败
  -> AP 返回1，三个体系均无 .res
```

`Warp CUDA warning` 不是本次失败原因：计划中明确使用 `device=cpu`，没有 CUDA driver 只是预期警告。

### 3. 定位过程

1. 检查三个 array task 日志，确认它们都在 MACE 模型加载阶段失败。
2. 检查 `/home/taokuijun/.cache/mace`，确认原始缓存为空。
3. 阅读已安装 MACE 的 `download_mace_mp_checkpoint()`，确认 `medium-mpa-0` 对应的缓存文件名为
   `macempa0mediummodel`。
4. 在可联网的登录节点下载模型到 taokuijun 的共享缓存。
5. 提交单候选 CPU single-point 作业 `548124`，确认计算节点从本地缓存加载模型并产生
   `.res` 和 `.extxyz`。
6. 使用显式本地模型路径创建新计划 `6a72fe66f2b3f4c1`，对同一候选库重新执行完整弛豫。

### 4. 解决方法

#### 4.1 本地模型缓存

模型保存为：

```text
/home/taokuijun/.cache/mace/macempa0mediummodel
```

文件大小约76 MB，SHA-256 为：

```text
75428afe3a1d7d8062e19bcaabd5c433623cabf308242ec9fb493e38604fb638
```

该目录位于 taokuijun 的共享家目录，登录节点和计算节点均可读。

#### 4.2 项目配置修复

torch-sim 内置预设从模型别名：

```text
torch-sim:mace:medium-mpa-0
```

改为显式本地路径：

```text
torch-sim:mace:/home/taokuijun/.cache/mace/macempa0mediummodel
```

新计划因此不依赖计算节点外网。由于 calculator 是科学运行快照的一部分，此修改会产生新的
`plan_id` 和 relaxation `run_id`，不会篡改原失败计划。

#### 4.3 提交前资产检查

`RelaxationConfig.validate_local_assets()` 会在启动 AP 前检查显式本地模型路径。如果文件不存在，
立即报告：

```text
本地模型文件不存在：<path>。请在可联网的登录节点预先下载，再提交计算任务。
```

这不能代替集群提交前的统一环境预检，但能防止 AP 静默尝试下载显式指定的本地模型。

### 5. 状态监控中的瞬时误报

新作业的 Sr4Ir 实际成功生成 `5/5` 结果，`summary.json.status=COMPLETE`，Slurm 也是
`COMPLETED (0:0)`。但 `watch` 在 Slurm 状态先变为 `COMPLETED`、共享文件系统尚未对监控进程
显示完整输出的瞬间，短暂报告：

```text
Slurm completed but expected output is incomplete
```

下一次 `status` 同步即恢复为 `SUCCEEDED=3`。这是共享文件系统可见性竞态，不是科学计算失败。

修复后，`COMPLETED + 本地输出暂不完整` 首先进入30秒观察窗口：

- 窗口内标记为 `UNKNOWN`，`watch` 继续轮询；
- 如果输出变得完整，转为 `SUCCEEDED`；
- 超过30秒仍不完整，才转为 `FAILED`。

### 6. 验证结果

#### 6.1 单元测试

```text
48 passed in 1.60s
```

新增测试覆盖：

- 显式本地模型缺失时的预检错误；
- torch-sim 预设使用本地 MACE-MPA-0 路径；
- Slurm `COMPLETED` 后输出可见性观察窗口。

#### 6.2 单候选计算节点测试

Job `548124` 在 `cn03` 上：

- 从 `/home/taokuijun/.cache/mace/macempa0mediummodel` 加载模型；
- 没有发起模型下载；
- 成功产生 `.res` 和 `.extxyz`；
- Slurm 结果为 `COMPLETED (0:0)`；
- 耗时46秒，峰值内存约2.7 GB。

#### 6.3 完整 pilot relaxation

新计划 `6a72fe66f2b3f4c1`、array Job `548136` 的最终结果：

| 化学式 | 输出 | Slurm | 耗时 | 峰值内存 |
|---|---:|---|---:|---:|
| Al3Pd2 | 5/5, COMPLETE | COMPLETED 0:0 | 2分11秒 | 约1.9 GB |
| LaDy | 5/5, COMPLETE | COMPLETED 0:0 | 36秒 | 约1.1 GB |
| Sr4Ir | 5/5, COMPLETE | COMPLETED 0:0 | 47秒 | 约1.3 GB |

最终计划状态：

```text
generation: SUCCEEDED=3
relaxation:torch_sim: SUCCEEDED=3
```

重复执行 relaxation `submit --dry-run` 返回：

```text
没有符合条件的待提交任务。
```

### 7. 结论

原始三个 relaxation 任务的失败原因是“计算节点无外网 + MACE-MPA-0 本地缓存缺失”。
模型已存入 taokuijun 的共享缓存，项目预设已改为显式本地路径，并新增模型资产预检。
同一冻结候选库的三个体系已全部完成 CPU torch-sim 弛豫，该错误已解决。

## Slurm array 主 ID 元素的 ASE 弛豫返回0但没有输出

### 1. 现象

三后端 Pilot 计划 `cfd0ce8cbefe3f5b` 的 ASE array Job `549259` 中，Al3Pd2 和 LaDy 成功，
Sr4Ir（array index 2）在约1.25秒内以 AP 返回码0结束，但5个输入均没有 `.res`，`ap.log` 为空。
日志中的实际环境为 `job=549259 array=2`，即该元素恰好使用了 array 主 Job ID。

### 2. 原因

generation 曾存在同类问题：AIRSSpy 调度器读取 `SLURM_JOB_ID` 查询剩余时间时，array 主 ID
不能精确表示当前 array 元素，可能读到错误的结束状态或剩余时间，从而在 walltime buffer 判断中
提前正常退出。generation 子进程环境已经把 ID 规范化为 `<SLURM_ARRAY_JOB_ID>_<SLURM_ARRAY_TASK_ID>`，
但 relaxation 子进程环境遗漏了这一处理，因此 ASE 的主 ID 元素重现了相同问题。

### 3. 修复

`build_relaxation_environment()` 现在检测 Slurm array 环境，并只在传给 AP 的子进程环境中设置：

```text
SLURM_JOB_ID=<SLURM_ARRAY_JOB_ID>_<SLURM_ARRAY_TASK_ID>
```

父进程环境不变。该修复统一作用于 torch-sim、ASE 和 Symmetrix，并新增单元测试验证 array ID
规范化以及父环境不被修改。
# MACE-Field 安装后 torch-sim 缺少 `mace_torchsim`（2026-08-26）

三后端计划 `bf9bcb2cec7515e9` 首次提交 torch-sim 作业 `549310` 后，三个数组元素均在约 9 秒内失败。
AP 日志中的第一条实质错误是：

```text
ModuleNotFoundError: No module named 'mace.calculators.mace_torchsim'
```

随后 torch-sim 回退到占位 `MaceModel`，又出现：

```text
TypeError: Can't instantiate abstract class MaceModel without an implementation for abstract method 'forward'
```

原因不是模型文件或 Slurm 资源不足。为提供真实 `MACEField` 而安装的 mdi-group/mace-field 分支版本标记为
`mace-torch 0.3.15`，尚未包含 torch-sim 0.6.1 期望的 MACE 0.3.16 第一方适配模块。因此同一次环境
替换修复了 Symmetrix checkpoint 导入，却破坏了 torch-sim 的入口。

解决方法是在 `/home/taokuijun/mace-field` 保留真实 `MACEField` 的同时，加入官方 MACE v0.3.16 的
`mace/calculators/mace_torchsim.py`。该模块引用了分支中不存在、且本轮普通 ScaleShiftMACE 模型不会使用的
`PolarMACE`，因此将导入失败回退为不可匹配类型。重新安装后验证：`MACEField`、`MaceTorchSimModel` 均可
导入，同一个本地 `.model` 可实例化为 torch-sim `MaceModel`，且 `pip check` 无破损依赖。受控重试作业
`549319` 最终 3/3 成功。原失败尝试保留在 `relax/torch_sim/failed/`，完整对比见计划目录下的
`three-backend-comparison.md`。
