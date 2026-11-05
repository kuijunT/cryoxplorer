# 报告目录索引

整理日期：2026-11-03。当前常用结果保留原路径，历史记录集中到 `archive/`。

| 入口 | 用途 |
| --- | --- |
| [当前 CSP 分析](csp-analysis-20261102/report.md) | L1/L3/L5/L8 的 formula 找回率、复杂度分析、案例和图表 |
| [匹配任务索引](matching/README.md) | 每次 `cryox match` 的独立目录、CSV、分组及命中结构 |
| [最新四等级双阶段匹配](matching/20261103-104209-L1-L3-L5-L8-both/README.md) | 2026-11-03：generation 和已收敛 relax，全量匹配及结构导出 |
| [历史归档](archive/README.md) | 性能测试、内存与进度快照、旧 Slurm 记录、历史导入和目录迁移依据 |

## 新任务如何命名

每个任务使用独立目录，推荐 `日期-任务名`，例如：

```text
reports/
  matching/
    20261103-L1-top10/
      matches.csv
      success.csv
      fail.csv
      structures/
  20261103-my-analysis/
    report.md
    figures/
  archive/
```

匹配任务示例（在项目根目录执行）：

```bash
cryox match \
  --csv data/benchmark/CSPbenchmark/csv/L1.csv \
  --run data/imported_runs/L1_1000 \
  --top-n 10 \
  --output reports/matching/20261103-L1-top10/matches.csv \
  --structures-output-dir reports/matching/20261103-L1-top10/structures
```

以上是命名约定，不会自动创建或提交计算任务。旧结果可继续通过本页入口查找。
正式结构在 `data/csp_csv/`，当前运行控制目录在 `data/imported_runs/`。
