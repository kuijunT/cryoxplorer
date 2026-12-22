# 04 · 分析结果

[English](README.md) · [Tutorial](../../docs/README.zh-CN.md) · [01](../01-prepare-inputs/README.zh-CN.md) · [02](../02-generate/README.zh-CN.md) · [03](../03-relax/README.zh-CN.md)

### 离线阅读真实示例，无需模型

从项目根目录执行，仅需 Python 标准库。随附汇总表来自第三课单候选 CPU 重放弛豫与理想 NaCl 的实际匹配，仅将参考路径改成了相对路径。

```bash
python examples/04-analyze/summarize.py examples/04-analyze/formula_summary.csv
```

每个阶段均有 1 次有效比较、1 个命中和 1 个成功组。两行来自同一候选。正式评测需提供独立的参考结构。

### 从自己的 run 生成 CSV

继续使用 02、03 的终端。以下分别读取 PyXtal 的纯生成任务和 NaCl 的重放任务。每份报告使用新的目录，因为附带的汇总表名称相同。

```bash
matcsg status "$WORK/runs/pyxtal" --json
matcsg match --run "$WORK/runs/pyxtal" --csv "$WORK/inputs/references.csv" \
  --stage generation --output "$WORK/analysis/initial/matches.csv"
matcsg match --run "$WORK/runs/replay" --csv "$WORK/inputs/references.csv" \
  --stage both --output "$WORK/analysis/both/matches.csv"
python "$EX/04-analyze/summarize.py" "$WORK/analysis/both/formula_summary.csv"
```

`matches.csv` 按候选、参考、阶段逐次记录结果；`formula_summary.csv` 中同一 formula、参考和阶段只要有一个候选命中，该组便成功。未知表示未得到确定结论。`success.csv` 包含成功组的全部候选行。相同 formula 有多参考或多任务时，组数可能超过唯一 formula 数。

### 对弛豫结果排序

```bash
matcsg select --run "$WORK/runs/replay" --formula NaCl --top-n 1 \
  --output "$WORK/analysis/selected.csv"
cat "$WORK/analysis/selected.csv"
```

此处筛选至少需要一个已提交的收敛终态，按每原子焓排序。只匹配收敛结构可设 `--stage relax`，只有该阶段接受数值型匹配 `--top-n`。task 任务按 `--task-id` 筛选，混合组成需加 `--composition`；匹配时为候选实际组成准备参考。
