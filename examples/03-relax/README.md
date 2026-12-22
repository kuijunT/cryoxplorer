# 03 · Relax structures

[中文](README.zh-CN.md) · [Tutorial](../../docs/README.md) · [01](../01-prepare-inputs/README.md) · [02](../02-generate/README.md) · [04](../04-analyze/README.md)

Use the workspace from lesson 01. Install AP, the selected backend and a model covering your elements, then set `MODEL_PATH` to its absolute filename. CPU is the default relaxation device.

```bash
test -r "${MODEL_PATH:?Set MODEL_PATH to a local relaxation checkpoint}"
```

### Generate and relax in one run

```bash
matcsg run --generator pyxtal --formula NaCl --generator-config "$EX/generators/pyxtal.yaml" --backend symmetrix --model "$MODEL_PATH" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/direct" --run-dir "$WORK/runs/direct"
```

For AIRSS or TCSP, take the corresponding generation command from lesson 02, append the same backend/model flags and choose fresh directories. For each MatterGen or CrystalFlow mode, keep its task YAML and GPU allocation, as in this conditional example. `runtime.device: cuda` controls generation; `--device` controls relaxation.

```bash
matcsg run --task-config "$WORK/inputs/mg-chemical-task.yaml" --backend symmetrix --model "$MODEL_PATH" \
  --num-structures 1 --workers 1 --omp-threads 2 --mkl-threads 1 \
  --output-dir "$WORK/outputs/mg-chemical-relax" --run-dir "$WORK/runs/mg-chemical-relax"
```

### Relax an existing fixed-formula library

After lesson 02 PyXtal, pass the structure root containing `NaCl/generation/*.cell`. The new run processes those candidates without resampling. For a conditional or mixed-composition task, use the direct task command above; copying a task tree into a formula library loses task identity.

```bash
matcsg run --formula NaCl --input-candidates "$WORK/outputs/pyxtal" --backend symmetrix --model "$MODEL_PATH" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/replay" --run-dir "$WORK/runs/replay"
```

```bash
matcsg status "$WORK/runs/replay" --json
cat "$WORK"/runs/replay/NaCl/records/a*.json
```

Check the terminal record: `CONVERGED` is eligible for ranking, `NONCONVERGED` has an endpoint but missed the criterion, and `FAILED` requires inspection of the run log. Inspect relaxed files under `outputs/replay/NaCl/relax/<backend>/<run_id>/`. To continue an interrupted run, use `matcsg resume "$WORK/runs/replay"` after the previous worker exits.
