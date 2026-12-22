# 03 · 弛豫结构

[English](README.md) · [Tutorial](../../docs/README.zh-CN.md) · [01](../01-prepare-inputs/README.zh-CN.md) · [02](../02-generate/README.zh-CN.md) · [04](../04-analyze/README.zh-CN.md)

沿用 01 的工作目录。准备 AP、所选后端和覆盖目标元素的模型，将 `MODEL_PATH` 设为权重的绝对路径。弛豫默认使用 CPU。

```bash
test -r "${MODEL_PATH:?Set MODEL_PATH to a local relaxation checkpoint}"
```

### 生成后立即弛豫

```bash
matcsg run --generator pyxtal --formula NaCl --generator-config "$EX/generators/pyxtal.yaml" --backend symmetrix --model "$MODEL_PATH" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/direct" --run-dir "$WORK/runs/direct"
```

AIRSS、TCSP 可沿用 02 对应的生成命令，增加相同的后端和模型参数，并更换两个输出路径。MatterGen、CrystalFlow 的各模式均沿用对应 task YAML 和生成 GPU 配额，以下为条件生成示例。生成设备由 `runtime.device: cuda` 控制，弛豫设备由 `--device` 控制。

```bash
matcsg run --task-config "$WORK/inputs/mg-chemical-task.yaml" --backend symmetrix --model "$MODEL_PATH" \
  --num-structures 1 --workers 1 --omp-threads 2 --mkl-threads 1 \
  --output-dir "$WORK/outputs/mg-chemical-relax" --run-dir "$WORK/runs/mg-chemical-relax"
```

### 弛豫已有的固定组成候选

完成 02 的 PyXtal 示例后，传入包含 `NaCl/generation/*.cell` 的结构根目录，新任务直接处理已有候选。对条件任务或混合组成任务使用上面的 task 直通方式，以保留任务身份。

```bash
matcsg run --formula NaCl --input-candidates "$WORK/outputs/pyxtal" --backend symmetrix --model "$MODEL_PATH" \
  --num-structures 1 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir "$WORK/outputs/replay" --run-dir "$WORK/runs/replay"
```

```bash
matcsg status "$WORK/runs/replay" --json
cat "$WORK"/runs/replay/NaCl/records/a*.json
```

以终态记录为准：`CONVERGED` 才能参与排序；`NONCONVERGED` 有终态结构但未达到收敛标准；`FAILED` 需查日志。弛豫产物位于 `outputs/replay/NaCl/relax/<backend>/<run_id>/`。若中断，待旧 worker 退出后执行 `matcsg resume "$WORK/runs/replay"`。
