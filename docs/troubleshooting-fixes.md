# Troubleshooting & Fixes（问题修复记录）

本文件只保留可迁移的诊断知识；作业号和计划号用于追溯，完整现场日志仍在 `ERRO_solve.md` 和 `run-*.md`。

## 1. Slurm array 主 ID 导致 AP 返回 0 但无输出

**症状**：generation 的 array 元素或 relaxation 的 ASE 元素在数秒内以 AP 返回码 0 结束，但候选/`.res` 数为 0，日志可能为空。generation 复现于计划 `7110bba12a1dae4b`，relaxation 复现于 `cfd0ce8cbefe3f5b`。

**根因**：Slurm 某个 array element 的 `SLURM_JOB_ID` 复用 array 主 ID。AIRSSpy 用该 ID 查询 `scontrol` 时读到其他元素的 `EndTime`，误判剩余时间不足并正常提前退出。`--walltime-buffer 0` 不能修复已过期的错误时间。

**修复**：仅在 AP 子进程环境中设置 `SLURM_JOB_ID=<SLURM_ARRAY_JOB_ID>_<SLURM_ARRAY_TASK_ID>`；worker 父环境保持不变。generation 另加 `--walltime-buffer 0` 作为边界保护，并在“AP 返回 0 但数量不足”时保留非空 stdout。

**验证**：回归测试覆盖精确 ID 和父环境不变；真实 array 修复作业 `547878` 三个 task 全部成功，原 pilot 的 Sr4Ir 重试生成 5/5。统一修复后覆盖 torch-sim、ASE、Symmetrix。

**排查提示**：看到“快成功、零产物”时先比较 `SLURM_JOB_ID`、array ID 和 `scontrol show jobid`，不要先修改 seed、候选或科学参数。

## 2. 计算节点初始化异常（cn07）

**症状 A：generation 启动前卡滞**。三后端运行的 generation array `555121` 全部落在 cn07，Python worker 未启动；`/usr/bin/python3` 正常，但项目环境 Python（包括 `python -S`）超时。

**症状 B：torch-sim import 卡滞**。pilot `353a96bfde4dddf5` 的 cn07 shard 运行约 38 分钟无结果，CPU 约 1 分 26 秒、内存约 820 MB；cn05/cn06 同候选可在约 20–45 秒完成。

**定位证据**：节点硬件/内核、模型哈希一致；cn05/cn06 `import torch` 约 1.4–1.5 秒，`import torch_sim` 约 4.5 秒，cn07 分别超过 15/20 秒。故障早于候选读取、模型加载和 FIRE 优化，不能归因于输入结构。

**修复与运维**：新增提交级 `--exclude NODELIST`，原样传给 `sbatch --exclude` 并写入 submission JSON；同时用 `--omp-threads BACKEND=N` 固化线程资源。管理员确认节点恢复前显式排除 cn07，恢复后取消；这不是永久黑名单。

**验证**：诊断计划 `2a04b4dedfe65a1e` 10/10 成功，主计划 `554648` 补齐 10/10；scheduler/CLI 回归测试通过。

## 3. MACE 模型在无外网计算节点下载失败

**症状**：CPU torch-sim 三个任务全部缺少 `.res`，AP 日志为 GitHub 下载 `mace-mpa-0-medium.model` 连接被拒绝。

**根因**：calculator 使用模型别名 `torch-sim:mace:medium-mpa-0`，共享缓存为空，计算节点尝试外网下载；`device=cpu` 的 CUDA warning 与失败无关。

**修复**：登录节点预下载模型到共享缓存（约 76 MB，SHA-256 `75428afe3a1d7d8062e19bcaabd5c433623cabf308242ec9fb493e38604fb638`）；内置预设改为显式本地路径；`validate_local_assets()` 在 AP 启动前拒绝缺失文件。

**验证**：单候选作业 `548124` 从本地加载且无下载；计划 `6a72fe66f2b3f4c1` 三个体系均 5/5 COMPLETE。后续模型路径变化应生成新 plan/run，不修改失败历史。

## 4. Symmetrix 共享缓存和 JIT 在 NFS 上竞争

**症状**：Symmetrix array AP 返回 0 但个别候选缺失（计划 `dcfa176b8cafb0fd` 六个 shard）；另一轮 streamed-edge 安装在共享 home NFS 上因 JIT cache 不支持 atomic no-replace rename 而 0 结果。

**根因**：多个 array element 写同一 `AIRSSPY_SYMMETRIX_CACHE`，或 Symmetrix native direct JIT 把需要原子发布的可重建文件写入 NFS；`.nfs*` 残留和并发替换会造成静默缺失/`_JitRequiredError`。

**修复**：每个 array element 使用 `<base>/<array_job_id>_<task_id>` 独立 AIRSSpy 缓存；`SYMMETRIX_JIT_CACHE` 指向节点本地 `/tmp/.../execution-jit`。源码、模型和结果仍放共享目录。

**验证**：六个缺失 task 定向重试后 200/200；DyCu 两结构验证 2/2；相关单元测试通过。共享文件系统不支持原子 rename 时，优先迁移可重建缓存而非放宽结果校验。

## 5. MACE-Field 安装破坏 torch-sim 入口

**症状**：安装 mdi-group/mace-field 后，torch-sim 报 `ModuleNotFoundError: mace.calculators.mace_torchsim`，随后占位 `MaceModel` 抽象类实例化失败；计划 `bf9bcb2cec7515e9`。

**根因**：分支版本标记为 mace-torch 0.3.15，而 torch-sim 0.6.1 期待官方 MACE 0.3.16 适配模块。Symmetrix 所需真实 `MACEField` 与 torch-sim 入口版本不一致。

**修复/验证**：保留真实 `MACEField`，补入官方 v0.3.16 `mace_torchsim.py`；对分支缺少的 `PolarMACE` 做不可匹配类型回退。`MACEField`、`MaceTorchSimModel` 和本地 `.model` 均可导入/实例化，`pip check` 正常；重试 `549319` 3/3 成功。升级后要同时验证两个后端入口。

## 6. 使用 AIRSS seed 模板进行后端 parity 验证

**症状**：Symmetrix 安装门禁第一次直接把 `ref_seed.cell` 交给 ASE，报 `Cell file must contain at least one between LATTICE_ABC and LATTICE_CART`。

**根因**：`ref_seed.cell` 是含 AIRSS 指令的模板，不是带晶格和坐标的具体周期结构，不能作为能量/力 parity 输入。

**修复/验证**：新增最小具体输入 `data/model/validation-si.cell`，用同一两原子周期结构重跑 MACE/Symmetrix 对照；能量、力、应力差均在预设容差内。以后安装或后端升级门禁必须使用具体结构 fixture，并单独测试 seed 模板解析。

## 7. Symmetrix 压缩包缺少递归依赖

**症状**：`symmetrix-private-streamed-edge.zip` 解压后应用源码存在，但六个 submodule 目录为空，直接构建无法得到完整依赖。

**定位与处置**：zip 不包含 Git submodule 内容；用 `.gitmodules` 与已知完整源码归档逐一比对 URL，再从受信任的本地归档补齐依赖，应用源码仍以新 zip 为准。重建 portable x86-64-v3/OpenMP 安装后执行 `symmetrix doctor --json`、native extension/hash、模型 parity 和 `pip check`。

**经验**：第三方压缩包不能假定等价于 `git clone --recursive`；构建前应验证依赖拓扑和二进制/模型校验和。

## 8. Symmetrix 大 shard 内存耗尽

**症状**：2026-09-01 的 45 formula、每 formula 1000 候选 Symmetrix 运行中，45 个 Slurm task 全部 `OUT_OF_MEMORY`，MaxRSS 均为 8 GiB，AP exit `-9`；但每个 formula 已有 5–153 个有效结果。

**判断**：这是执行形状（一个 AP 进程长期处理 1000 结构）导致的驻留内存问题，不是收敛失败。部分有效 `.res` 必须保留用于恢复。

**处置**：不要盲目提高内存或删除候选；优先在同一 formula task 内以约 2 结构短 chunk 回收/重启 AP，并逐步 pilot 测量 MaxRSS。2-structure 作为独立 array 会产生 22,500 个元素，受账户上限约束不可取。

**实现**：relaxation 配置新增 `process_chunk_size`，默认值为1。一个 formula shard 仍由一个 Slurm task 负责，runner
在 `shards/<index>/chunks/<chunk>/` 中逐 chunk 启动 AP；每个 chunk 的有效 `.res` 会先发布到 shard 和公式级目录，再
启动下一个 AP。chunk summary 保留在现场目录，顶层 summary 继续按 shard 聚合；因此 `process_chunk_size=1` 确实
表示每个 AP 进程只处理一个结构。

**推荐参数**：45 个 formula 使用 `shard_size=1000`、`process_chunk_size=10`、`array_concurrency=45`、
`cpus-per-task=2`、`omp_threads=2`，内存先用4–6 GiB做3 formula pilot；确认 `MaxRSS` 稳定后再扩展。这个方案避免
22,500个 array element，同时保持45个 formula task 并行。

**验证**：配置、计划快照、chunk 发布和结果聚合已有回归覆盖；全套单元测试为68 passed。正式 pilot 仍必须以 Slurm
`MaxRSS`、有效结果数和完整 summary 作为验收条件。由于此前部分体系在约5个结构后就触发 OOM，chunk=10 必须先做 pilot。

**2026-09-13 pilot 结果**：计划 `37bc0a265a922863` 的 45 个 formula 以 `process_chunk_size=10`、6 GiB 内存提交为
`567110`。最终 40 个 formula 完整完成（42,212 个有效 `.res`），`PaO`、`SmFe5`、`DyCu`、`Ti2Cd` 和 `PrC2`
在 AP 返回 `-9` 后被 Slurm 标记 `OUT_OF_MEMORY`，仍分别保留了 5、111、485、650、961 个有效结果。失败 step
的 `MaxRSS` 约为 6.29 GiB，说明 chunk=10 在这些体系上仍超过 6 GiB cgroup 限制；其余完整任务的峰值约
3.3–5.3 GiB。后续重试应先将失败 formula 单独改用更小 chunk（建议从 2 或 5 开始）或提高内存，并保留本次部分结果，
不要对全部 45 个 formula 盲目重跑。

**8 GiB 定向 retry 结果（job `567550`）**：只重提未完成索引 `5,27,28,30,37`。`Ti2Cd` 成功补齐至 1,000/1,000；
`PaO`、`DyCu`、`PrC2`、`SmFe5` 在 8 GiB 下仍被 OOM killer 终止，峰值约 8.39 GiB。当前剩余缺失分别为
`PaO` 5、`DyCu` 5、`PrC2` 9、`SmFe5` 9 个结构。后续应只对这四个 formula 使用 `process_chunk_size=1`（或单结构
小批次）再试，必要时再申请更大内存；不要继续用 chunk=10 重复提交。

**chunk=5 定向 retry 结果（job `568316`）**：为避免重算，建立计划 `b4c1f15c31cc657d`，将原 run 中 1,562 个已验证
`.res` 按新 chunk 边界迁移，仅提交 `DyCu`、`PaO`、`PrC2`、`SmFe5` 四个 formula。四个任务均在第一个含缺失结果的
5-结构 chunk 处 OOM，8 GiB `MaxRSS` 约 8.39 GiB，未新增有效结果。因此这些体系的下一步参数应固定为
`process_chunk_size=1`；已迁移的结果和原 run 保持不变。

**chunk=1 定向 retry 结果（job `568467`）**：四个 formula 均改为单结构 AP，但仍在各自第一个缺失结构上达到 8 GiB
上限，`DyCu`、`PaO`、`PrC2`、`SmFe5` 均未新增结果。此时瓶颈是单个结构/计算状态的内存峰值，而不是 chunk 累积；
继续拆分 chunk 已无意义，应改为申请更大内存、隔离节点/环境，或单独诊断这些 candidate。

**内存机制判断**：四个失败输入的初始结构只有约 3–12 个原子，因此不能把峰值简单归因于结构大小。每个 AP/Symmetrix
进程还需要常驻 MACE/Symmetrix 模型、JIT/运行时缓冲区、邻居图及能量/力导数；在优化晶胞和应力时，还会保留晶胞自由度
及其导数。AIRSS 候选中的近距离原子、极端晶胞或优化过程中几何塌缩，可能使邻居数和中间张量瞬时膨胀。压力
`0.001 GPa` 本身不是 OOM 证据，但晶胞/应力优化会增加这部分工作量。

Slurm 的 `-9`、`OUT_OF_MEMORY` 和约 8.39 GiB `MaxRSS` 表明是 cgroup 在单个 candidate 计算期间杀掉进程，而不是 chunk
之间的累计驻留；成功 candidate 的 3–5 GiB 峰值也支持“少数异常几何/优化路径”的判断。下一步应对四个缺失 candidate
分别申请更大内存做单候选诊断，启用 `--keep` 保存轨迹，记录每步晶胞体积、最小原子间距、neighbor 数和 `MaxRSS`；在确认
几何异常后，再决定增加内存、增加几何保护或调整科学优化参数。

**12 GiB / 4 CPU 验证（job `568631`）**：四个单结构任务实际均由 Slurm 分配 4 CPU（`Cpus_allowed_list` 为4核），
但 `OMP_NUM_THREADS` 保持2以避免额外工作区。`DyCu`、`PaO`、`PrC2`、`SmFe5` 仍全部 OOM，batch `MaxRSS` 约
12.58 GiB。由此确认增加 CPU 不会解决该问题，12 GiB 也不足；下一次不应仅继续增加线程，而应先用更高内存完成
candidate 级诊断并观察优化轨迹。

**异常 candidate 定位**：8 GiB 和 12 GiB 两轮单结构 AP 都稳定停在同四个输入，排除了 chunk 累积泄漏：

| Formula | Candidate | Chunk | 首次明显发散 |
| --- | --- | ---: | --- |
| `PaO` | `PaO-260901-124348-8b5b4e` | 5 | FIRE step 5，`fmax=153577.64` |
| `PrC2` | `PrC2-260901-124503-6e267d` | 961 | FIRE step 16，能量约 `4.74e33` |
| `DyCu` | `DyCu-260901-124319-fd6194` | 485 | FIRE step 32，`fmax=1808.30` |
| `SmFe5` | `SmFe5-260901-124358-5d6269` | 111 | FIRE step 37，`fmax=1.43e9` |

输入级筛查将每个 candidate 与同 formula 的1,000个输入比较。四者只有3–12个原子，周期最短原子间距分别约
2.23、3.81、2.80、2.43 Angstrom，没有原子重叠；晶胞体积、密度和边长也没有共同的极端离群特征。AP 日志显示
初始能量/力计算均成功，随后 FIRE 的能量和力跨多个数量级发散，并出现 ASE `ExpCellFilter` 的 `ComplexWarning`
（形变梯度对数产生复数）。因此“异常”位于可变晶胞优化路径：晶胞进入非物理或近奇异状态后，周期邻居图和模型
中间张量急剧膨胀，最终触发 OOM；不是原始 `.cell` 文件过大，也不是提高 CPU 可以解决的问题。

**处置原则**：不要继续单纯增加内存重跑这四个 candidate。应将它们标记为 relaxation-diverged，并在 runner/AP 层加入
发散保护：能量、`fmax`、晶胞体积、最短晶格矢量或形变条件数超过阈值时立即终止当前 candidate，记录失败原因后继续
下一个结构。若需要区分模型问题与晶胞优化问题，可分别运行初始 single-point、固定晶胞位置优化和带保守 cell-step
限制的单候选诊断；只有后两者结果合理时才考虑重新纳入统计。这里确认的是每个 formula 当前遇到的第一个阻塞 candidate；
排在它们后面的其他缺失 candidate 尚未执行，不能据此判断为正常，跳过阻塞项后仍需逐个应用同一发散检查。

## 9. 弛豫不收敛结构归档

**实现**：runner 现在在每个 run 下创建 `fail/`。`.res` 中明确标记 `REM ML Relax converged False` 的结构，或单结构
AP 日志中出现 `ComplexWarning`、`nan/inf`、或 FIRE 能量/力绝对值超过 `1e6` 的结构，会被移出正常结果目录并复制原始
`.cell` 到 `fail/<candidate>.cell`。能量阈值按输入结构的原子数归一化为每原子能量（当前上限 `1e6 eV/atom`），最大力
上限为 `1e6 eV/Angstrom`。若 AP 已产生 `.res`，该文件也会放入 `fail/`。

**执行行为**：失败 candidate 会计入 `failed_candidate_ids`，不会计入有效 `output_count` 或 `packed.res`，但不会阻塞后续
结构。所有 candidate 要么产生有效 `.res`，要么进入 `fail/` 后，run 汇总为 `COMPLETE`；原始 `generation/` 输入保持不变。

**限制**：日志只能在单结构 chunk 时精确关联 candidate；当前默认 `process_chunk_size=1`，因此能准确归档本次发现的发散结构。
多结构 chunk 若只能确认 chunk 级发散，不会擅自把所有输入标记为失败。

## 10. 共享文件系统可见性竞态

**症状**：Slurm 已 `COMPLETED`，但监控瞬间看不到完整 summary/结果，或最终聚合只看到 96/100 文件；随后文件出现。

**修复**：状态监控对“COMPLETED + 输出暂不完整”先等待 30 秒并标为 `UNKNOWN`；所有 shard 完成时，finalizer 最多重扫 5 秒再聚合。超时仍不完整才判失败。

**原则**：Slurm 是运行证据，科学文件完整性才是成功条件；不能用一次瞬时目录列表直接重试或计入成功率。

## 11. 中断、损坏结果和可恢复状态

**实现**：AP 先写 `<run_id>/.working/`，通过 `TITL/CELL/SFAC/END` 校验后 `Path.replace()` 发布；`SIGTERM/SIGINT` 被 worker 转发，写 `INTERRUPTED` summary。无 summary 时扫描 `.working/`、锁和 `run.json` 推断 `RETRYABLE`。重试只为缺失 candidate 建输入，保留 attempts 和原始日志。

**验证**：受控 SIGTERM 场景先完成 3/5，续算仅处理 2 个；损坏 `.res` 被隔离重算；完整套件 53 passed。

## 通用诊断顺序

1. 同时查看 Slurm 终态、AP 返回码、summary 状态和预期/实际文件数。
2. 记录 hostname、array 精确 ID、线程环境、模型路径/哈希和关键 stdout/stderr。
3. 用单候选或 `shard_size=1` 在不同节点做隔离复现，先排除输入和执行形状。
4. 仅对可恢复状态重试；需要改模型、线程、shard 或科学参数时建立新 plan，并链接旧记录。
