# 弛豫任务突发中断恢复方案

## 目标

同一个 formula 含多个 candidate 时，Slurm TIMEOUT、`scancel`、节点故障或进程异常退出后，重新执行原来的
`airss-slurm submit` 命令应复用已完整落盘的 candidate，只补算缺失或损坏的 candidate。完整运行仍直接跳过，
科学参数和确定性 `run_id` 不改变。

## 写入与发布模型

每次 AP 尝试写入运行目录下的 `.working/`：

```text
<run_id>/
├── .working/               # 当前 attempt 的临时工作区
│   ├── inputs/             # 仅本次缺失 candidate
│   └── <candidate>.res     # AP 正在写入或已写完的结果
├── <candidate>.res         # 校验后原子发布的正式结果
├── attempts/               # 历次日志、summary 和未完成工作区
├── run.json
├── summary.json
└── packed.res
```

结果必须满足以下最低完整性条件才允许复用：UTF-8 可读；首条有效记录的 `TITL` candidate ID 匹配；存在
`CELL` 和 `SFAC`；最后一条有效记录为 `END`。通过校验后使用同一文件系统内的 `Path.replace()` 原子发布。
未通过校验的正式 `.res` 会进入对应 attempt 的 `invalid-results/`，不会被计为已完成。

## 中断路径

relaxation sbatch 脚本包含：

```bash
#SBATCH --signal=B:TERM@60
```

Slurm 在时限前 60 秒向 batch step 发送 `SIGTERM`。脚本使用 `exec python ...`，保证 worker 直接接收信号。
worker 将信号转发给独立进程组中的 AP，等待其退出，扫描 `.working/`，原子发布已完整结果，并写入状态为
`INTERRUPTED` 的 summary。该 attempt 返回失败，使 Slurm 不会误报完整成功，但本地状态会变为 `RETRYABLE`。

若发生 `SIGKILL`、节点掉电或文件系统瞬断，worker 可能无法写 summary。下一次状态检查仍会扫描正式目录和
`.working/`；只要存在有效结果，或 `run.json` 仍为 `RUNNING`，运行就标记为 `RETRYABLE`。续算启动时先发布
可恢复结果，再归档上次 attempt，只为缺失 candidate 创建新输入。

## 与原功能的兼容性

- `COMPLETE` 且所有结果通过校验：保持原行为，直接跳过 AP。
- 正常 `PARTIAL`：保持候选级续算，只是 AP 改为先写 `.working/`。
- 首次正常运行：CLI、计划格式、`run_id`、正式 `.res` 路径和 summary 路径不变。
- `packed.res`：成功或完全恢复后由正式 candidate 结果按稳定顺序重建。
- 多 formula job array、三个后端、线程限制和 Slurm array ID 修复不变。
- 非主线程的本地 `max_workers` 不安装 Python 信号处理器；Slurm worker 在主线程运行，使用完整中断处理。

## 已验证场景

受控测试启动独立 Python worker，AP 完成 `Si-001` 至 `Si-003` 后停住，测试向 worker 发送真实 `SIGTERM`。
第一次 summary 为 `INTERRUPTED` 且输出 3/5；第二次仅收到 `Si-004`、`Si-005`；前三个结果字节未变化；
最终 summary 为 `COMPLETE`。另一个测试模拟无 summary、`run.json=RUNNING`、结果仅存在于 `.working/`，状态
正确识别为 `RETRYABLE`。另有损坏 `.res` 隔离重算测试。完整测试套件结果为 53 passed。

每个 summary 和最终 run record 还记录：

```json
{
  "elapsed_seconds": 12.345678,
  "cumulative_elapsed_seconds": 34.56789,
  "attempt_count": 2
}
```

`elapsed_seconds` 是当前 attempt 的墙钟时间；`cumulative_elapsed_seconds` 是同一 `run_id` 所有已归档
attempt 加当前 attempt 的累计墙钟时间；`attempt_count` 包含当前 attempt。旧 summary 没有耗时字段时，累计值
由 `started_at` 和 `finished_at` 回算。这些字段不等于 CPU 时间，CPU 时间和峰值内存仍以 Slurm `sacct` 为准。

## 限制

- 已完成的定义是通过当前最低 SHELX/AIRSS 文本包络校验，不代表结构在科学意义上已收敛。
- 中断发生在 AP 尚未写完某 candidate 时，该文件会被视为无效并重新计算。
- 共享文件系统若在状态检查时不可见，仍可能暂时显示 UNKNOWN/BLOCKED，应先排除存储故障再重提。
- Slurm 对 `--signal` 的具体投递行为受集群配置影响；无论预告信号是否到达，无 summary 扫描都是最终兜底。
