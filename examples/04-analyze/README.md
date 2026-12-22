# 04 · Analyze the results

[中文](README.zh-CN.md) · [Tutorial](../../docs/README.md) · [01](../01-prepare-inputs/README.md) · [02](../02-generate/README.md) · [03](../03-relax/README.md)

### Read a real example without running a model

Run from the checkout root. Only standard-library Python is needed. The supplied summary is from the lesson 03 single-candidate CPU replay against the teaching NaCl reference. Only the reference path was made portable.

```bash
python examples/04-analyze/summarize.py examples/04-analyze/formula_summary.csv
```

Expect one evaluated comparison, one match and one successful group **at each stage**. Both rows describe the same candidate. For an experimental benchmark, supply independent reference structures.

### Produce the CSVs from your own run

In the same shell as lessons 02–03, use the PyXtal generation run or the NaCl replay run below. Each match report needs its own fresh directory because sidecar summaries share filenames.

```bash
matcsg status "$WORK/runs/pyxtal" --json
matcsg match --run "$WORK/runs/pyxtal" --csv "$WORK/inputs/references.csv" \
  --stage generation --output "$WORK/analysis/initial/matches.csv"
matcsg match --run "$WORK/runs/replay" --csv "$WORK/inputs/references.csv" \
  --stage both --output "$WORK/analysis/both/matches.csv"
python "$EX/04-analyze/summarize.py" "$WORK/analysis/both/formula_summary.csv"
```

`matches.csv` has one row per candidate/reference/stage comparison. In `formula_summary.csv`, one hit makes the formula/reference/stage group successful. An unknown group lacked a definite outcome. `success.csv` includes all rows of successful groups. For multiple references or tasks, group counts may exceed the number of distinct formulas.

### Rank relaxed candidates

```bash
matcsg select --run "$WORK/runs/replay" --formula NaCl --top-n 1 \
  --output "$WORK/analysis/selected.csv"
cat "$WORK/analysis/selected.csv"
```

Selection requires at least one committed, converged endpoint here and ranks by enthalpy per atom. To match only converged relaxation candidates use `--stage relax`; numeric match `--top-n` is available only for that stage. For task-based runs, select by `--task-id` and add `--composition` for mixed compositions. Provide references for the actual candidate compositions.
