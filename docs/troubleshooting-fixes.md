# Troubleshooting & Fixes（问题修复记录）

本文件只保留可迁移的诊断知识；作业号和计划号用于追溯，完整现场日志仍在 `ERRO_solve.md` 和 `run-*.md`。



## 2026-10-31：L5 全部 environment_error，NFS 不支持 JIT 原子发布

**症状与证据**：L5_1000 的 44 个 formula 均在第一次 AP 初始化后停止，无 FIRE/RES，AP 返回 0。
隔离重放并开启 AP 日志捕获到 `_JitRequiredError` / `JitPublicationUnsupported`：
`the JIT cache filesystem does not support atomic no-replace rename`。
旧默认 JIT 路径在 NFS 运行目录，artifacts 为空；临时 /tmp 性能测试正常。

**根因**：统一 Workflow 的默认缓存目录调整把 executable JIT 放回 NFS，引入回归；Symmetrix 所需的
RENAME_NOREPLACE 在该挂载不受支持。已安装 AP CLI 把日志级别设到 CRITICAL 以上，屏蔽原始异常，
只能由项目的“零返回却没有优化证据”保护停止。Kokkos 冷模型转换阶段的 1/2 线程预警不是本次失败根因。

**修复**：ap.py 默认使用用户私有节点本地 /tmp/cryoxplorer-<uid>/symmetrix-jit（0700），
保留运行内的模型 JSON 缓存。显式缓存仍被尊重，但启动前验证所有权、权限、非符号链接和 atomic no-replace 能力。
不支持的路径在模型加载前失败，明确输出缓存路径/原因；ap_start 同时记录 CPU affinity 和有效线程/缓存环境。
未修改安装环境或科学算法，OMP=2/MKL=1、优化阈值和内存进程隔离保持原样。

**验证**：161 项测试通过；另在 NFS 工作目录进行 2 formula×冷/暖缓存共 4 次原生 200 步重放，
均提交有效非收敛结果，无环境错误。两任务分别绑定 0–1、2–3；暖缓存 CPU 秒/墙钟为 1.58、1.56，
确认双核实际计算。冷转换可能仍打印线程预警，不能据该行判断实际只有一个核；暖缓存无该预警。

**清理与范围**：按用户明确授权，保留诊断证据后清理 L5_1000 下 44 个 relax 树及失败 replay 控制目录；
生成库、generation-orig、seed 和生成记录逐文件 SHA256 前后核对。详细清单/结果和证据归档见
reports/benchmarks/L5-failure-20261031-011523/。未启动整批生产弛豫。

**剩余风险**：本地临时缓存可能被系统清理而重新编译；显式 NFS 缓存会被拒绝。有效非收敛输出不等于达到 fmax。

## 2026-10-30：NFS4 上状态查询报 Bad file descriptor

**症状/证据**：对当前 L5_1000 运行执行 status --watch，在 lock_is_held 的 flock 调用报 errno 9。
findmnt 确认数据目录位于 nfs4；该探测通过只读句柄申请排他锁。

**根因与修复**：当前 NFS4 不允许该只读句柄申请排他锁；formula worker 持有的是独占锁，
status 改为申请非阻塞共享锁即可检测 writer，保持只读、不创建锁文件。计算侧锁逻辑不变。

**验证**：模拟 NFS 的 EBADF 回归；实际 watch 成功读取当前运行并显示两条进度，退出观察后仍有 20 个运行任务，
生成计数继续增长。另覆盖只读观察的 Ctrl-C、快照不写入及 Slurm 查询限频。

**剩余风险**：进度来自最近一次已提交快照，长 AP 批次内不会逐步增加；缓存调度状态最多滞后 10 秒。

## 2026-10-30：统一 Workflow 的原生 AP 零退出码、零结果保护

**症状/证据**：临时 Si 原生 search 冒烟中，AP 可能在 calculator 初始化失败后返回 0；没有 FIRE 或 RES，
本机 AP 日志级别计算还会抑制部分异常。仅看退出码会把环境失败误当候选处理完成。

**根因**：AP 的逐候选异常处理与进程退出码不是同一语义；重构前主路径没有成功目标所需的严格提交协议。
DEBUG 重放确认了 `_JitRequiredError: Execution JIT cache root must be private; use permissions 0700`：
新建缓存目录的默认 0755 不满足原生要求。HOME 不可写是另一种环境限制，运行内缓存也避免依赖该位置。

**修复**：计数只依据经过哈希、格式、有限值、组成和明确收敛校验的候选记录；对已生成候选但没有优化证据/
结果的零返回调用停止并保留工作区。默认转换/JIT cache 改到 run/formula 目录并以 0700 创建；只修复 run 内自有 JIT 目录的权限，
显式外部共享缓存若非私有则明确拒绝，不擅自修改外部权限。
保留原生 AP 输出，不修改外部安装；环境错误不消耗大量候选预算，也不伪造成收敛失败。

**验证**：fake 覆盖零退出环境错误、优化后候选错误、缺失输出和中断恢复；原生测试使用临时 Si 候选、
本地模型与两个最大优化步数，显式 CRYOX_RUN_AP_INTEGRATION=1 才启用。未使用正式候选库或提交真实 Slurm。

**剩余风险**：AP 初始化前的几何/模型异常可能都表现为无优化证据，采用保守停止策略，需检查 run.log 后恢复。
原生单结构冒烟不代表所有化学式的收敛率或长时内存保证；实际资源仍需 pilot。旧版本运行记录与解决办法见下方历史条目。

## 2026-10-29：本地 Symmetrix 长 AP 进程累积内存

**症状**：直接运行 `bash scripts/relax_L1_1000_local.sh` 能推进弛豫，但用户观察到内存持续增长。
CPU 分配修复只解决绑核，不限制每个 AP 进程处理的结构数。

**证据与根因**：代码检查确认，本地 `relax_formula` 直接将全部 pending 候选交给一次 AP 调用；
已有 `process_chunk_size=1` 只在 Slurm shard 分块路径生效。因此原生库/模型中跨结构保留的内存无法通过
进程退出回收。本次检查时已无 AP 进程，未获取现场 RSS 增长曲线，也未确认原生库内部具体保留对象。

**修复**：本地 Symmetrix 现在按 `process_chunk_size` 分批启动 AP，脚本提供 `PROCESS_CHUNK_SIZE=1`。
每批退出后保存有效/失败结果，下一批使用新进程和原 CPU 槽位；`ap.log` 保留全部批次日志，但发散检查只
读取当前批次区间。相同配置的旧平铺结果及 `.working` 可用 `--retry-incomplete` 恢复，目录和 run ID 不变。

**验证**：临时 AP 替身故意按候选保留内存；测试确认 1/2 结构批次使用不同 PID，单进程保留量受批大小限制，
日志和 packed 结果完整。另覆盖旧结果恢复、缺失结果停止及重试、发散后正常候选、SIGTERM 中断续算，
并确认同一公式的后续 AP 进程保持 CPU 槽位不变；Slurm 回归通过。

**剩余风险**：真实 Symmetrix 的长时间 RSS 曲线仍需实际运行验证；批次回收不限制单结构的内存峰值，
20 个并发模型仍有固定内存成本。默认每结构重启会增加初始化耗时，增大批次需先验证内存上限。
未修改 backend 实现、生产数据或启动/停止正式实验。

## 2026-10-29：本地 Symmetrix 并发 worker 全部绑定 CPU 0

**症状与证据**：`bash scripts/relax_L1_1000_local.sh` 启动 20 个单线程 AP 后，首个 FIRE 行出现缓慢。
父进程允许使用 CPU 0–63，但全部 20 个 AP 主线程的 `Cpus_allowed_list` 都是 0；采样进程的
`schedstat` 显示实际 CPU 计算约 10 秒、运行队列等待约 154 秒。随后 FIRE 能推进，属于资源争用而非全部崩溃。

**根因**：每个进程继承相同 CPU 集合，并设置 `OMP_NUM_THREADS=1`、`OMP_PROC_BIND=spread`、
`OMP_PLACES=threads`；OpenMP 各自选择同一个首核，没有跨进程分配 CPU。

**修复**：本地调度层以 `sched_getaffinity(0)` 为边界分配固定、不重叠的 CPU 槽位，通过 `taskset`
在 AP 启动前绑定；任务结束后归还槽位。默认保持单线程并自动限制并发；`--auto-threads` 才自动增加
每任务 OMP/Kokkos 线程数。槽位和有效线程配置保存在 `run.json`，Slurm shard 维持原资源策略。
在有序停止旧任务后，可用 `bash scripts/relax_L1_1000_local.sh --retry-incomplete` 保留相同配置续算。
启用 `--auto-threads` 可能改变有效配置及 run ID，不能假定会续用原目录。

**验证**：临时 AP 替身进程实际读取自身 CPU 亲和性，确认两个并发槽位不重叠、后续任务复用槽位、
自动模式线程数与槽位一致、父环境不变；单元测试覆盖非连续 CPU 集合、预算限制、异常归还和启动前报错。

**剩余风险**：旧进程不会自动采用修复；未干预正在运行的实验。自动多线程的实际科学计算吞吐仍需 pilot
验证，不能从分配核数推断加速倍数。分配以逻辑 CPU 为单位，仅协调同一次调用；多个独立启动需外部分区。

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

**实现**：runner 现在在每个 run 下创建 `fail/`。`.res` 中明确标记 `REM ML Relax converged False` 的结构，或 AP
日志中出现 `ComplexWarning`、`nan/inf`、或 FIRE 能量/力绝对值超过 `1e6` 的结构，会被移出正常结果目录并复制原始
`.cell` 到 `fail/<candidate>.cell`。能量阈值按单结构输入的原子数归一化为每原子能量（当前上限 `1e6 eV/atom`），最大力
上限为 `1e6 eV/Angstrom`。若 AP 已产生 `.res`，该文件也会放入 `fail/`。

runner 在 AP 进程运行期间每 0.2 秒轮询日志，并用进程组信号终止已确认发散的 AP，避免等到 AP 自然退出或被 OOM
杀掉。多结构 chunk 检测到发散时，先发布已经校验的结果，再把尚未解析的候选拆成单结构 chunk 重试；不会把同批尚未
执行的候选直接全部标记为失败。每次运行的 `run.json` 同时记录 `SYMMETRIX_JIT_CACHE`，便于区分共享缓存问题。

**执行行为**：失败 candidate 会计入 `failed_candidate_ids`，不会计入有效 `output_count` 或 `packed.res`，但不会阻塞后续
结构。所有 candidate 要么产生有效 `.res`，要么进入 `fail/` 后，run 汇总为 `COMPLETE`；原始 `generation/` 输入保持不变。

**限制**：该保护针对日志中已出现的数值发散信号；如果 AP 在没有 `ComplexWarning`、非有限数或超阈值 FIRE 行的
最终评估阶段静默卡住，仍需要结合 Slurm walltime/MaxRSS 排查。轮询目前会重复读取当前 chunk 日志，极长日志在共享文件系统
上可能增加少量 I/O；不设置固定的短超时，以免误杀正常但耗时较长的结构。旧的 `process_chunk_size=10` 计划可以继续恢复，
但建议先用新 runner 的小规模 pilot 验证 MaxRSS 和发散率。

## 10. 共享文件系统可见性竞态

**症状**：Slurm 已 `COMPLETED`，但监控瞬间看不到完整 summary/结果，或最终聚合只看到 96/100 文件；随后文件出现。

**修复**：状态监控对“COMPLETED + 输出暂不完整”先等待 30 秒并标为 `UNKNOWN`；所有 shard 完成时，finalizer 最多重扫 5 秒再聚合。超时仍不完整才判失败。

**原则**：Slurm 是运行证据，科学文件完整性才是成功条件；不能用一次瞬时目录列表直接重试或计入成功率。

## 11. 中断、损坏结果和可恢复状态

**实现**：AP 先写 `<run_id>/.working/`，通过 `TITL/CELL/SFAC/END` 校验后 `Path.replace()` 发布；`SIGTERM/SIGINT` 被 worker 转发，写 `INTERRUPTED` summary。无 summary 时扫描 `.working/`、锁和 `run.json` 推断 `RETRYABLE`。重试只为缺失 candidate 建输入，保留 attempts 和原始日志。

**验证**：受控 SIGTERM 场景先完成 3/5，续算仅处理 2 个；损坏 `.res` 被隔离重算；完整套件 53 passed。

## 12. `cryox benchmark --source csv` 元数据输入需要 MP 访问

**症状**：对 `data/benchmark/CSPbenchmark/CSPbenchmark_test_data.csv` 运行 benchmark 时，如果未设置
`MP_API_KEY`，会提示需要 MP 访问且不会生成输出 CSV。

**根因**：该源文件只有 `material_id`、组成元数据、原子数和空间群等 10 列，没有内嵌 `cif_string`。元数据本身不足以
计算真实的逐位点对称性，因此需要通过 `material_id`/formula 查询 MP 结构。

**处置**：设置 `MP_API_KEY` 后直接使用含 `material_id`/formula 的元数据 CSV；程序会补齐 MP 结构并写出完整字段和
`ref_{formula}.cif`。如果不允许联网，则继续使用已经生成的历史分级 CSV；benchmark 不再接受内嵌
`formula,cif_string` 的本地结构 CSV。

**验证**：元数据路径新增 fake-MP 单元测试；无 MP key 的失败路径已验证。原始元数据文件不会被原地修改。

## 13. datasets reference 路径、重试和 CSV 空值异常

**症状**：`cryox getref --csv input.csv` 默认输出的 `reference_cif` 可能多包含一层 CSV 目录名，按 CSV
父目录解析后找不到实际 CIF；用户 CIF 含注释或排版差异时，相同输入的第二次 dataset 构建可能报
`内容不同`；benchmark 元数据的空单元格可能变成字符串 `nan`。

**证据**：定向复现中，getref 写入的路径与实际 CIF 相差一层临时目录；同一带注释 CIF 首次被原样复制，
二次却与 `CifWriter` 文本比较；Pandas 读取空 `formula/source/material_id` 后的标量值为 `NaN`。

**根因**：`_prepare_flat_rows()` 将 `reference_dir.parent` 当作 dataset 路径基准，随后又按 CSV 父目录解析；
`_publish_reference()` 首次保留源文本、重试时使用规范化文本；benchmark 直接对 Pandas 标量执行 `str()`。

**修复**：getref 以输入 CSV 父目录为唯一路径基准；reference 统一写入规范化 CIF，对已有 CIF 也先解析再规范化比较；
benchmark 在 formula alias、source、material ID 和 reference 路径入口统一将 Pandas missing scalar 转为空字符串。

**关联修正**：`build_dataset()` 在 reference 写入前检查已有输出；formula fallback 选中 MP 结构后使用真实 MP ID；
旧下载脚本改为直接依赖 `datasets.mp/schema`。

**验证**：回归用例覆盖上述场景；`compileall` 和五个无网络定向验证通过。当前环境未安装 `pytest`，
尚未运行完整测试集。

**剩余风险**：新发布 CIF 不保留源文件注释和排版；dataset references 整体目录仍不是事务性发布，这部分留待 P2。

## 通用诊断顺序

1. 同时查看 Slurm 终态、AP 返回码、summary 状态和预期/实际文件数。
2. 记录 hostname、array 精确 ID、线程环境、模型路径/哈希和关键 stdout/stderr。
3. 用单候选或 `shard_size=1` 在不同节点做隔离复现，先排除输入和执行形状。
4. 仅对可恢复状态重试；需要改模型、线程、shard 或科学参数时建立新 plan，并链接旧记录。

## 14. Symmetrix 单结构启动等待和 24 小时中断（2026-10-20）

计划 `cc13af8c51f0dc2b` 为避免 AP/Symmetrix 内存累积而使用 `process_chunk_size=1`，因此每个 100 结构
shard 顺序启动 100 次 AP。`DyPb3`
最近 chunk 的墙钟时间约 14–15 分钟，但 CPU 时间只有 15–20 秒，`ap.log` 中首个 `FIRE` 行通常在
启动后约 14 分钟出现。运行环境还把所有 array element 的 `SYMMETRIX_JIT_CACHE` 指向固定节点本地
目录，array 并发 20 时可能产生 JIT 初始化竞争；Kokkos 同时报告可用线程 1、请求线程 4。

`607373_0` 的 `ErCo5` shard 在 walltime 到期后收到 SIGTERM，summary 保留为可恢复的 PARTIAL 状态。
`process_chunk_size=1` 对高风险 formula 是必要的内存保护，不能全局替换为更大的 chunk。修复顺序是：先保持
`process_chunk_size=1`，降低 array 并发到 4–8 并隔离 JIT 缓存；在脚本中设置
`KOKKOS_NUM_THREADS`、`OMP_PROC_BIND` 和 `OMP_PLACES`；再将 JIT 缓存隔离到每个 array element 的节点本地目录，
用首个 FIRE 时间、CPU 时间、MaxRSS 和缺失结果数验证效果。只有 MaxRSS 稳定的低风险 formula 才试用
`process_chunk_size=5` 或更大值。完整分析和参数建议见仓库根目录的 `fix.md`。

## 15. Symmetrix 模型缓存命中仍有重复导入开销（2026-10-30）

**症状与证据**：`process_chunk_size=1` 时每结构首次 FIRE 前约等待 6.7 秒。函数计时表明，模型缓存已存在，
`_symmetrix_model_file()` 仍花 3.3–3.7 秒导入 `symmetrix.extract_mace_data` 及其 Torch/MACE 依赖。

**根因与修复**：AIRSSpy 在检查缓存存在性之前导入转换模块。将导入移至缓存缺失分支；补丁和离线安装说明见
`patches/airsspy/README.md`。从现用提交的隔离源码构建 wheel 安装至 `.Structure-search`，不引入其他源码改动。

**验证**：缓存与 ML runner 共 41 项、安装包缓存 7 项、项目 relaxation runner/CLI 回归 41 项测试通过。
新进程实际缓存查询约 0.00044 秒，
没有加载转换模块或 Torch/MACE。La3Cu3Bi4、40 原子、1 CPU、200 步前后各三次复测，结果文件逐字节一致；
总耗时中位数 13.34 → 9.33 秒，首次 FIRE 前 6.70 → 3.49 秒，峰值 RSS 1318 → 657 MiB。
详细产物位于 `reports/benchmarks/airsspy-cache-hit-20261030/`。

**边界**：首次缓存缺失仍需转换；单候选复测均达到 200 步且未收敛，此数据比较的是相同优化工作量。
未来重装 AIRSSpy 可能覆盖修复，应采用附带补丁的 wheel 或确认上游已修复；原始 wheel 可用于回滚。

同日也修复了用户自改源码 `/home/taokuijun/airsspy` 中相同的导入顺序问题，保留原有改动；本地源码 41 项
测试通过，缓存命中实测约 0.00052 秒且未加载转换依赖。以后从该源码构建的包将包含修复，说明见其
`docs/performance/symmetrix-cache-hit-lazy-import.md`。
