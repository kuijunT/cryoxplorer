# 02 · 生成候选结构

[English](README.md) · [Tutorial](../../docs/README.zh-CN.md) · [01](../01-prepare-inputs/README.zh-CN.md) · [03](../03-relax/README.zh-CN.md) · [04](../04-analyze/README.zh-CN.md)

[交互式 Notebook：生成、弛豫与结果分析](../../tests/structure_search_walkthrough.ipynb)

先完成 01。下面各段独立选择；建议先跑 **PyXtal**，这是通往 03 和 04 最短的离线 CPU 路径。下面的命令都只生成初始结构。

### PyXtal · 指定空间群

本课使用随机晶格。若想先核对安装和参考匹配，按[固定晶格 NaCl 示例](../../docs/cli-parameters.zh-CN.md#example)运行。两个示例使用不同的运行目录。

```bash
matcsg run --generator pyxtal --formula NaCl --generator-config "$EX/generators/pyxtal.yaml" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/pyxtal" --run-dir "$WORK/runs/pyxtal"
```

查看 `outputs/pyxtal/NaCl/generation/` 中的 CELL。此配置指定 225 号空间群和四个 NaCl 单元（8 个原子）。其他组合可能因空间群不兼容而少产或失败。

### AIRSS · 单公式或批量 CSV

```bash
matcsg run --generator airss --formula Si --seed-cell "$WORK/inputs/si.cell" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/airss-single" --run-dir "$WORK/runs/airss-single"
```

```bash
matcsg run --generator airss --csv "$WORK/inputs/formulas.csv" --seed-cell "$WORK/inputs/si.cell" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/airss-csv" --run-dir "$WORK/runs/airss-csv"
```

CSV 为**每个 formula** 分配一次尝试。seed 规定几何约束；研究任务需按体系选择约束。

### TCSP · 模板替换

```bash
matcsg run --generator tcsp --formula SrTiO3 --generator-config "$WORK/inputs/tcsp.yaml" --topn 1 \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/tcsp" --run-dir "$WORK/runs/tcsp"
```

`--topn` 控制模板 formula 数；`--num-structures` 限制保留的有序候选数。实际候选较少时可正常以 `inputs_exhausted` 结束。

### MatterGen 与 CrystalFlow · 在已分配 GPU 上运行

[结构生成参数指南](../../docs/generation-controls.zh-CN.md)列出全部 13 个官方模型和性质条件。调整模型 YAML 中的路径后，可运行[三组带隙任务](../generators/mattergen/band-gaps.yaml)。

修改循环列表即可只运行一种模式；资源均已就绪时可运行全部四种。模型 YAML 的采样批大小为 2，申请 3 个样本会检查最后一个余批。

```bash
for mode in mg-base mg-chemical cf-csp cf-dng; do
  matcsg run --task-config "$WORK/inputs/$mode-task.yaml" \
    --num-structures 3 --workers 1 --omp-threads 2 --mkl-threads 1 \
    --output-dir "$WORK/outputs/$mode" --run-dir "$WORK/runs/$mode" || break
done
```

`mg-base` 与 `cf-dng` 为无条件生成；`mg-chemical` 要求同时含 Li、O，比例可变；`cf-csp` 要求晶胞恰含 Na4Cl4。结构在 `outputs/<模式>/tasks/<task_id>/generation/`。应查候选记录里的实际组成；固定 seed 的独立 GPU run 尚不能保证严格复现。

```bash
matcsg status "$WORK/runs/pyxtal" --json
find "$WORK/outputs/pyxtal" -name "*.cell"
```
