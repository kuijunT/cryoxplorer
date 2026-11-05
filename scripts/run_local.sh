#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="/home/taokuijun/airss-benchmark"
ACTIVATE_SCRIPT="/home/taokuijun/.Structure-search/bin/activate"
OUTPUT_DIR="$PROJECT_ROOT/data/csp_csv/local-search"
RUN_DIR="$OUTPUT_DIR/.workflow/local-search"

# 修改这里：可以使用 FORMULAS，或将 CSV_PATH 设置为含 formula 列的 CSV。
FORMULAS=(Si)
CSV_PATH=""
TARGET_SUCCESSES=500
MAX_ATTEMPTS=10000
MAX_WORKERS=20
OMP_THREADS=1
MKL_THREADS=1
CHUNK_SIZE=1

cd "$PROJECT_ROOT"
source "$ACTIVATE_SCRIPT"

if [[ -f "$RUN_DIR/run.json" ]]; then
  # 已有运行的计算参数保持冻结；修改参数时请使用新的 RUN_DIR。
  exec cryox resume "$RUN_DIR" --workers "$MAX_WORKERS" "$@"
fi

input_args=()
if [[ -n "$CSV_PATH" ]]; then
  input_args=(--csv "$CSV_PATH")
else
  for formula in "${FORMULAS[@]}"; do
    input_args+=(--formula "$formula")
  done
fi

exec cryox run "${input_args[@]}" \
  --run-dir "$RUN_DIR" \
  --output-dir "$OUTPUT_DIR" \
  --seed-cell "$PROJECT_ROOT/ref_seed.cell" \
  --target-successes "$TARGET_SUCCESSES" \
  --max-attempts "$MAX_ATTEMPTS" \
  --workers "$MAX_WORKERS" \
  --omp-threads "$OMP_THREADS" \
  --mkl-threads "$MKL_THREADS" \
  --chunk-size "$CHUNK_SIZE" \
  "$@"
