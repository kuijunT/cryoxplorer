# Stage 3：超算并行弛豫与性能测试方案

> 状态：初始讨论稿，暂不执行。
>
> 本文档用于后续多轮讨论、修订和评审。只有在关键参数、资源配置、错误处理和验收标准全部确认后，才进入代码实现与超算执行阶段。

## 1. 阶段目标

使用同一套已冻结 AIRSS 初始结构，分别测试 torch-sim、普通 ASE calculator 和 Symmetrix 三条 ML 弛豫路径，完成：

- 基于 Slurm job array 的大规模并行弛豫；
- 可重入、可检查的候选分片任务；
- 成功、未收敛、超时和失败状态记录；
- CPU、GPU、批处理和 OpenMP 性能比较；
- 为后续结构评价提供完整的 `.res` 结果和运行溯源。

本阶段不重新生成候选结构，不建立数据库，不恢复独立的 `backends`、`store` 或 `orchestration` 模块。

## 2. 当前数据基线

截至本方案创建时，仓库中的实际数据为：

| 项目 | 数量 |
|---|---:|
| Benchmark 系统 | 800 |
| Benchmark 唯一化学式 | 790 |
| 已生成候选的化学式 | 198 |
| 每个已生成化学式的候选数 | 1000 |
| 已生成候选总数 | 198,000 |
| `generation-orig` 原始结构总数 | 198,000 |
| 已有弛豫 `.res` | 0 |
| 当前结构数据大小 | 约 1.6 GB |

当前 198 个组成完整覆盖 L1 的 198 个唯一化学式。L3 只有 1 个化学式与当前数据重合，L5 和 L8 尚无已生成候选。因此，初始 pilot 和第一轮正式任务只考虑当前这 198 个组成。

候选结构位置：

```text
data/airss_structures/<formula>/generation/*.cell
```

原始结构位置：

```text
data/airss_structures/<formula>/generation-orig/*-orig.cell
```

## 3. 当前代码能力

现有 `relaxation` 模块已经支持：

- `ap run relax --code ml`；
- `airss-generate --formula <formula> --count <n>` 单公式候选生成命令；
- torch-sim、ASE 和 Symmetrix 三个内置预设；
- torch-sim 的 `device` 和 `batch_size`；
- OpenMP/MKL 线程设置；
- 不同化学式的本地 `max_workers` 并行；
- 输入结构复制和 SHA256 记录；
- 确定性 `run_id`；
- `run.json`、`summary.json` 和 `ap.log`；
- 检查预期 `.res` 是否全部生成；
- 完整运行重复提交时自动跳过。

当前默认 `RelaxationConfig` 中的主要数值为：

```text
optimizer = FIRE
fmax = 0.1 eV/Å
max_iterations = 200
pressure_gpa = 0
```

正式运行时仍应显式记录并确认这些参数，不依赖隐含默认值。

## 4. 当前缺少的必要能力

当前代码尚不能完整满足超算任务要求：

1. 一个化学式的 1000 个候选不能拆成多个独立 shard；
2. 部分生成 `.res` 后重新运行会因为目录不完整而停止，不能只续算缺失结构；
3. `summary.json` 中的成功只表示输出文件完整，不等于结构真正收敛；
4. ASE/Symmetrix 的收敛状态和优化步数尚未汇总；
5. torch-sim 当前 `.res` 不包含可靠的优化步数和严格收敛状态；
6. 尚无 Slurm task manifest、job array 脚本和结果收集脚本；
7. 尚未记录 CPU 核时、GPU 时、GPU 利用率和显存峰值；
8. 尚未实现 attempt 和 retry 记录；
9. 当前本地环境没有 `sbatch`、`sacct` 或 `scontrol`，Slurm 脚本只能静态检查，必须在超算环境验证。

## 5. 总体设计

不在同一个 Slurm 数组中混合三种后端，而是建立三个独立数组：

```text
torch-sim GPU array:
    formula × candidate shard

ASE CPU array:
    formula × candidate shard

Symmetrix CPU array:
    formula × candidate shard
```

三个数组合起来仍表示：

```text
测试体系 × 初始结构分片 × 后端
```

分开数组的原因是 GPU、CPU、线程数、walltime 和并发配额不同。每个 Slurm array task 内固定使用：

```text
max_workers = 1
```

进程级并行由 Slurm array 完成，单个任务内部不再额外启动多个 AP 进程。

## 6. 初始候选分片建议

以下仅为初始估计，必须经过 pilot 后调整：

| 后端 | 每个组成的 shard 数 | 每个 shard 候选数 | 198 个组成的任务数 |
|---|---:|---:|---:|
| torch-sim GPU | 4 | 250 | 792 |
| ASE CPU | 20 | 50 | 3960 |
| Symmetrix CPU | 20 | 50 | 3960 |

总任务数初步约为 8712。

候选分片应基于稳定排序后的候选 ID，使用确定性 round-robin：

```python
selected = [
    path
    for index, path in enumerate(sorted_candidates)
    if index % num_shards == shard_index
]
```

CLI 计划增加：

```text
--shard-index
--num-shards
```

示例：

```bash
airss-relax \
  --formula Ag3Rh \
  --backend symmetrix \
  --shard-index 3 \
  --num-shards 20
```

分片信息必须写入 `run.json` 和 `summary.json`。每个 shard 的输入文件不同，现有输入哈希机制可自然产生不同 `run_id`。

## 7. 断点续算与重试设计

完整任务重复提交时继续使用现有跳过逻辑。对于不完整任务，计划只重新计算缺少 `.res` 的候选：

1. 读取预期候选清单；
2. 检查已经存在的有效 `.res`；
3. 将缺失候选复制到本次 attempt 的输入目录；
4. 只对缺失结构调用 AP；
5. 保留每次 attempt 的独立日志；
6. 更新统一汇总，不覆盖之前的失败记录。

建议目录：

```text
data/airss_structures/<formula>/relax/<backend>/<run_id>/
├── inputs/
├── attempts/
│   ├── attempt-001/
│   │   ├── inputs/
│   │   └── ap.log
│   └── attempt-002/
│       ├── inputs/
│       └── ap.log
├── run.json
├── summary.json
├── packed.res
└── <candidate_id>.res
```

初始自动重试只针对：

- 缺失输出；
- Slurm timeout；
- 明确的临时环境错误。

不自动改变 `fmax`、优化器、batch size 或数值精度。任何参数变化都应产生新的 `run_id`，不能伪装成同一次 retry。

## 8. 状态记录

第一版候选终态计划使用：

```text
CONVERGED
NOT_CONVERGED
COMPLETED
MISSING_OUTPUT
TIMEOUT
UNSUPPORTED_ELEMENT
OUT_OF_MEMORY
NUMERICAL_ERROR
FAILED
UNKNOWN_ERROR
```

状态来源：

- ASE/Symmetrix：解析 `.res` 中的 `ML Relax converged`、`ML Relax status` 和 `ML Relax steps`；
- torch-sim：当前有 `.res` 时先标记为 `COMPLETED`，不能无依据标记为 `CONVERGED`；
- timeout：结合 Slurm job state 和 attempt 记录；
- OOM、元素不支持和数值错误：根据 AP 日志中的明确异常信息分类；
- 无法可靠分类的错误：保存原始错误并记为 `UNKNOWN_ERROR`。

需要明确区分：

```text
产物生成成功 != 几何优化收敛
```

## 9. Slurm 文件规划

不增加 Python orchestration 包，使用静态 TSV manifest 和三个简单 Slurm 脚本：

```text
workflows/slurm/
├── torch_sim_gpu.sbatch
├── ase_cpu.sbatch
├── symmetrix_cpu.sbatch
└── README.md

reports/slurm/
├── torch_sim_tasks.tsv
├── ase_tasks.tsv
└── symmetrix_tasks.tsv
```

manifest 初始字段：

```text
task_id
formula
backend
shard_index
num_shards
candidate_count
```

Slurm task 的基本执行逻辑：

```bash
source ~/.mlp/bin/activate

task=$(sed -n "$((SLURM_ARRAY_TASK_ID + 2))p" reports/slurm/symmetrix_tasks.tsv)
IFS=$'\t' read -r task_id formula backend shard_index num_shards candidate_count <<< "$task"

airss-relax \
  --formula "$formula" \
  --backend "$backend" \
  --shard-index "$shard_index" \
  --num-shards "$num_shards" \
  --max-workers 1 \
  --omp-threads "$SLURM_CPUS_PER_TASK" \
  --mkl-threads 1
```

Slurm partition、account、walltime、memory、GPU 类型、array 并发上限等必须根据目标超算环境填写，不在当前草案中硬编码。

## 10. 初始资源建议

### 10.1 torch-sim GPU

```text
GPU：1
CPU：4～8
AP 进程：1
batch_size：8 起步
每个 shard：250 个候选起步
```

初始并发形式：

```bash
#SBATCH --array=0-791%<GPU并发配额>
#SBATCH --gres=gpu:1
```

### 10.2 ASE CPU

```text
CPU：8 起步
OMP_NUM_THREADS：8
MKL_NUM_THREADS：1
AP 进程：1
每个 shard：50 个候选起步
```

### 10.3 Symmetrix CPU

```text
CPU：8 或 16 起步
OMP_NUM_THREADS：SLURM_CPUS_PER_TASK
MKL_NUM_THREADS：1
AP 进程：1
每个 shard：50 个候选起步
```

以上资源仅用于 pilot 起点，不能直接视为正式最优设置。

## 11. 性能指标与来源

| 指标 | 初始数据来源 | 说明 |
|---|---|---|
| 总墙钟时间 | `sacct ElapsedRaw` | Slurm 记录优先于应用层时间 |
| 单结构平均时间 | `ElapsedRaw / input_count` | 同时报告按成功输出数归一化的数值 |
| 实际 CPU 时间 | `sacct TotalCPU` | 表示实际使用 CPU 时间 |
| 分配 CPU 核时 | `ElapsedRaw × AllocCPUS / 3600` | 用于计算预算比较 |
| GPU 时 | `ElapsedRaw × GPU数量 / 3600` | 用于计算预算比较 |
| CPU 内存峰值 | `sacct MaxRSS` | shard 级别 |
| batch size | `run.json` | 仅 torch-sim 有效 |
| OpenMP 线程数 | `run.json`、`SLURM_CPUS_PER_TASK` | ASE/Symmetrix 重点测试 |
| GPU 利用率 | `nvidia-smi` 定时采样 | 若集群 GPU TRES 完整，可改用 TRES |
| GPU 显存峰值 | `nvidia-smi` 定时采样 | 与 batch size 一起分析 |
| 弛豫成功率 | 候选状态汇总 | 与产物完整率分开报告 |
| 平均优化步数 | `.res` REM 元数据 | 当前仅 ASE/Symmetrix 可靠 |
| 重试次数 | attempt 数量 | 不覆盖旧 attempt |

GPU 任务可暂定每 5 秒采样：

```bash
nvidia-smi \
  --query-gpu=timestamp,index,utilization.gpu,memory.used \
  --format=csv \
  --loop=5 > "gpu-${SLURM_JOB_ID}.csv" &

monitor_pid=$!
trap 'kill "$monitor_pid" 2>/dev/null || true' EXIT
```

具体命令需要在目标超算验证 NVIDIA 驱动、MIG 和 Slurm GPU 绑定方式。

## 12. OpenMP 并行扩展测试

OpenMP 扩展测试只使用固定的小型候选 shard，不对 198,000 个结构全量扫描。初始线程数矩阵：

```text
1、2、4、8、16
```

对相同候选、相同后端和相同弛豫参数计算：

```text
speedup(N) = time(1) / time(N)
efficiency(N) = speedup(N) / N
```

初始选择 3～5 个不同原子数和组成复杂度的化学式。只有确认线程扩展规律后，才确定正式 ASE/Symmetrix 的 `cpus-per-task`。

## 13. Pilot 计划

正式全量运行前，按以下顺序执行 pilot：

1. 选择 3～5 个不同规模的 L1 化学式；
2. 每个体系只运行 20～50 个候选；
3. 三后端使用相同模型和显式弛豫参数；
4. torch-sim 测试多个 batch size；
5. ASE/Symmetrix 测试 1、2、4、8、16 个 OpenMP 线程；
6. 验证 `.res`、状态解析和性能记录；
7. 人工制造一次 timeout 或中断，验证缺失结果续算；
8. 根据 walltime、内存和失败率确定正式 shard 大小；
9. 评审 pilot 报告后再决定是否提交 198 个组成。

Pilot 不用于形成最终科学结论，只用于确定资源参数和验证流程。

## 14. 存储控制

当前 AP 的 ML 路径可能保留 `.traj` 和 `.extxyz` 中间文件。对 198,000 个候选和三个后端全量运行时，这可能显著扩大存储占用。

在正式执行前必须决定：

- 是否保留每个候选的 `.traj`；
- 是否只保留 `.res`、日志和 JSON；
- 完整运行后是否删除工作目录中的输入副本；
- `packed.res` 是否作为便捷副本长期保存；
- 失败任务的中间文件保留多久。

初始建议：

- 永久保留 `.res`、`run.json`、`summary.json` 和 AP/Slurm 日志；
- pilot 阶段保留 `.traj` 和 `.extxyz`；
- 正式全量运行根据 pilot 的实际占用决定是否清理成功任务中间文件；
- 失败 attempt 保留足够信息用于诊断。

## 15. 当前限制

### 15.1 torch-sim 收敛信息

当前 torch-sim AP 路径不会可靠保存每个候选的优化步数和严格收敛状态。因此第一版只能报告其产物完成率，不能与 ASE/Symmetrix 直接比较平均优化步数。

后续需要在以下方案中选择：

1. 扩展 AIRSSpy torch-sim runner，写出收敛状态和优化步数；
2. 第一轮报告中将 torch-sim 的这两项记为不可用；
3. 使用其他可验证指标代替，例如最终最大力，但需要额外解析或计算。

### 15.2 三后端弛豫自由度

当前 torch-sim 和 ASE/Symmetrix 在零压力时的晶胞优化行为并不完全一致。当前方案可以比较执行性能和工程稳定性，但不能自动视为严格等价的科学弛豫对照。

### 15.3 超算环境未知

本地环境没有 Slurm 命令，当前无法确认：

- partition 和 account；
- GPU 型号与数量；
- 单任务最大 walltime；
- array 最大规模和并发限制；
- CPU 核数和 NUMA 布局；
- Slurm GPU/TRES accounting；
- 模型和数据应放在共享文件系统还是节点本地存储。

这些信息是最终定稿前的必要输入。

## 16. 初始实现顺序

仅在方案最终确认后按以下顺序实施：

1. 增加候选分片参数和测试；
2. 增加不完整运行的 missing-only retry；
3. 增加 attempt 日志和重试次数；
4. 解析 ASE/Symmetrix 收敛状态和步数；
5. 增加候选状态汇总；
6. 增加三个任务 manifest 生成器；
7. 增加三个 Slurm job array 脚本；
8. 增加 `sacct` 和 GPU 采样结果汇总；
9. 编写 pilot 使用说明；
10. 运行单元测试和本地假 AP 测试；
11. 在超算上执行最小 smoke test；
12. 执行 pilot；
13. 根据 pilot 修改正式参数；
14. 经最终评审后提交全量任务。

## 17. 待讨论和确认的问题

以下问题必须在执行前逐项确认：

- [ ] 目标超算的 partition、account 和 QoS；
- [ ] GPU 型号、GPU 并发配额和 CUDA 环境；
- [ ] CPU 节点核数、NUMA 和最大 walltime；
- [ ] Slurm array 大小与并发限制；
- [ ] 三后端是否必须执行完全相同的晶胞自由度；
- [ ] 正式使用的 `fmax` 和 `max_iterations`；
- [ ] torch-sim batch size 测试范围；
- [ ] ASE/Symmetrix OpenMP 线程测试范围；
- [ ] 每个后端的正式 shard 大小；
- [ ] timeout 后的最大 retry 次数；
- [ ] 哪些错误允许自动重试；
- [ ] 是否保留 `.traj`、`.extxyz` 和输入副本；
- [ ] GPU 利用率使用 `nvidia-smi` 还是 Slurm TRES；
- [ ] 是否扩展 AIRSSpy 以记录 torch-sim 收敛状态和步数；
- [ ] 是否需要同一参数重复运行以评估性能波动；
- [ ] L3～L8 的候选生成时间表。

## 18. 阶段验收条件

进入正式全量执行前至少满足：

- 候选分片是确定性的，不重叠且不遗漏；
- 同一 shard 完整结果可以安全跳过；
- 中断后只续算缺失候选；
- 每次 attempt 有独立日志；
- ASE/Symmetrix 可正确区分收敛与未收敛；
- torch-sim 的状态限制已在报告规范中明确；
- Slurm manifest 可以复现任务展开结果；
- 三个 Slurm 脚本分别通过最小 smoke test；
- pilot 给出 shard walltime、内存、吞吐量和失败率；
- CPU/GPU 性能指标可以从日志和 accounting 数据复算；
- 存储增长在项目配额内；
- 最终资源参数和运行预算经过人工确认。

## 19. 修订记录

| 版本 | 日期 | 状态 | 主要变化 |
|---|---|---|---|
| 0.2 | 2026-08-20 | 讨论稿 | 增加可供 Slurm array 调用的单公式 `airss-generate` CLI |
| 0.1 | 2026-08-20 | 初始讨论稿 | 根据当前 198 × 1000 候选数据和现有 AP 弛豫封装建立初始方案 |
