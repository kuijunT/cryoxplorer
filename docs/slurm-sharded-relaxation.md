# 三后端 Slurm 分片弛豫示例

本文展示如何把每个 formula 的候选结构切成多个 Slurm array task，并同时运行 torch-sim、ASE 和 Symmetrix。
所有命令均在 `/home/taokuijun/airss-benchmark` 下执行。

## 并行模型

```text
总结构并发 = torch_sim array 并发 x batch_size
             + ASE array 并发
             + Symmetrix array 并发
```

每个 relaxation array element 只负责一个确定的 `(formula, backend, shard_index)`。ASE 和 Symmetrix
在 shard 间通过独立进程并行；torch-sim 除 shard 并行外，还在单个进程内使用向量化 `batch_size`。

对于 20 个 formula、每个 formula 1000 个候选、`shard_size=100`，每个后端生成 200 个 relaxation task。

## 创建三后端计划

```bash
cd /home/taokuijun/airss-benchmark
source /home/taokuijun/.Structure-search/bin/activate

airss-slurm plan \
  --csv data/benchmark/crystal_bench_v1/csv/L1.csv \
  --candidate-count 1000 \
  --seed-cell ref_seed.cell \
  --structures-root data/airss_structures \
  --plan-root reports/slurm \
  --backend torch_sim \
  --backend ase \
  --backend symmetrix \
  --shard-size torch_sim=100 \
  --shard-size ase=100 \
  --shard-size symmetrix=100 \
  --batch-size torch_sim=4
```

计划目录会新增：

```text
reports/slurm/<plan_id>/
├── tasks.tsv
├── relaxation-tasks-torch_sim.tsv
├── relaxation-tasks-ase.tsv
└── relaxation-tasks-symmetrix.tsv
```

计划是不可变快照。修改 `shard_size`、`batch_size` 或其他弛豫参数会生成新的 `plan_id`。

## 生成候选

先预览，再提交：

```bash
airss-slurm submit reports/slurm/<plan_id> \
  --phase generation --array-concurrency 20 --cpus-per-task 1 --mem 4G --time 04:00:00 --dry-run

airss-slurm submit reports/slurm/<plan_id> \
  --phase generation --array-concurrency 20 --cpus-per-task 1 --mem 4G --time 04:00:00
```

等待 generation 完成并确认候选数严格等于计划的 1000：

```bash
airss-slurm watch reports/slurm/<plan_id> --interval 30
```

## 同时提交三个后端

以下设置最多使用 100 个单核 relaxation worker。torch-sim 的结构级并发为 `40 x 4 = 160`，
三个后端合计约同时优化 220 个结构。

```bash
airss-slurm submit reports/slurm/<plan_id> \
  --phase relaxation \
  --all-backends \
  --backend-concurrency torch_sim=40 \
  --backend-concurrency ase=40 \
  --backend-concurrency symmetrix=20 \
  --cpus-per-task 1 \
  --mem 8G \
  --time 12:00:00 \
  --dry-run

airss-slurm submit reports/slurm/<plan_id> \
  --phase relaxation \
  --all-backends \
  --backend-concurrency torch_sim=40 \
  --backend-concurrency ase=40 \
  --backend-concurrency symmetrix=20 \
  --cpus-per-task 1 \
  --mem 8G \
  --time 12:00:00
```

`--all-backends` 为每个后端提交独立 array。`--cpus-per-task`、`--mem` 和 `--time` 在此模式下由三个后端
共享。如果需要不同内存或时限，分别执行三次 `submit --backend <name>`。

## 输出与恢复

```text
data/airss_structures/<formula>/relax/<backend>/<run_id>/
├── .locks/
│   ├── shard-0000.lock
│   └── finalize.lock
├── shards/
│   ├── 0000/
│   │   ├── .working/
│   │   ├── run.json
│   │   ├── summary.json
│   │   └── ap.log
│   └── 0001/
├── <candidate_id>.res
├── packed.res
├── run.json
└── summary.json
```

不同 shard 的 candidate 范围不重叠。每个 shard 先在独立工作目录运行，通过结果校验后再原子发布到共享
run 目录。最后一个完成的 shard 在 `finalize.lock` 下检查全部结果并重建 `packed.res`。

查看进度和只重试失败分片：

```bash
airss-slurm status reports/slurm/<plan_id>
airss-slurm watch reports/slurm/<plan_id> --interval 30

airss-slurm retry reports/slurm/<plan_id> \
  --phase relaxation --all-backends --max-retries 2 \
  --backend-concurrency torch_sim=40 \
  --backend-concurrency ase=40 \
  --backend-concurrency symmetrix=20 \
  --cpus-per-task 1 --mem 8G --time 12:00:00
```

## 参数标定

建议先用 2 个 formula 比较 torch-sim 的 `batch_size=1/2/4/8`。记录每结构耗时、`peak_rss_mb` 和 Slurm
`MaxRSS` 后再扩大并发。ASE 和 Symmetrix 保持 `batch_size=1`，通过减小 `shard_size` 或增加 array concurrency
提高并行度。当前集群的单 array 上限为 1001 个元素；单后端任务数超过该值时应拆分数据计划。
