# 02 · Generate candidates

[中文](README.zh-CN.md) · [Tutorial](../../docs/README.md) · [01](../01-prepare-inputs/README.md) · [03](../03-relax/README.md) · [04](../04-analyze/README.md)

[Interactive walkthrough in Chinese: generate, relax and analyze](../../tests/structure_search_walkthrough.ipynb)

Complete lesson 01 first. Choose any one block; **PyXtal** is the shortest offline CPU path into lessons 03 and 04. All commands below generate initial structures.

### PyXtal · fixed symmetry

This lesson samples a lattice. To check installation and reference matching first, use the [fixed-cell NaCl example](../../docs/cli-parameters.md#example). Keep the two runs in separate directories.

```bash
matcsg run --generator pyxtal --formula NaCl --generator-config "$EX/generators/pyxtal.yaml" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/pyxtal" --run-dir "$WORK/runs/pyxtal"
```

Look for one CELL under `outputs/pyxtal/NaCl/generation/`. The configuration requests space group 225 and four units of NaCl (8 atoms). Rejected symmetry attempts can shorten other searches.

### AIRSS · one formula or a CSV batch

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

The CSV requests one attempt **per formula**. The seed sets geometric constraints; choose suitable constraints for research runs.

### TCSP · template substitution

```bash
matcsg run --generator tcsp --formula SrTiO3 --generator-config "$WORK/inputs/tcsp.yaml" --topn 1 \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/tcsp" --run-dir "$WORK/runs/tcsp"
```

`--topn` counts template formulas; `--num-structures` caps the ordered candidate pool. A smaller available pool can end with `inputs_exhausted`.

### MatterGen and CrystalFlow · allocated GPU

For all 13 checkpoints, including property targets, see the [generation guide](../../docs/generation-controls.md).
Try the [three-row band gap task](../generators/mattergen/band-gaps.yaml) after setting the paths in its companion model YAML.

Choose one line at a time in the loop below by changing the list, or run all four if all model resources are ready. The model YAML uses batch size 2; three samples exercise a final batch of one.

```bash
for mode in mg-base mg-chemical cf-csp cf-dng; do
  matcsg run --task-config "$WORK/inputs/$mode-task.yaml" \
    --num-structures 3 --workers 1 --omp-threads 2 --mkl-threads 1 \
    --output-dir "$WORK/outputs/$mode" --run-dir "$WORK/runs/$mode" || break
done
```

`mg-base` and `cf-dng` sample unconditional structures. `mg-chemical` requests Li and O, with a variable ratio. `cf-csp` requests exactly Na4Cl4 in the cell. The task output is `outputs/<mode>/tasks/<task_id>/generation/`. Check the actual composition in candidate records. Fixed seeds do not guarantee identical independent GPU runs.

```bash
matcsg status "$WORK/runs/pyxtal" --json
find "$WORK/outputs/pyxtal" -name "*.cell"
```
