#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
ACTIVATE_SCRIPT="/home/taokuijun/.Structure-search/bin/activate"

# 历史候选只读；新结果和控制记录写入当前项目，不恢复归档任务。
ARCHIVE_ROOT="/home/taokuijun/airss-benchmark"
CSV_PATH="$PROJECT_ROOT/data/benchmark/CSPbenchmark/csv/L8.csv"
INPUT_DIR="$ARCHIVE_ROOT/data/AIRSS/csp_csv/L8_1000"
OUTPUT_DIR="$PROJECT_ROOT/data/AIRSS/L8-relax"
RUN_DIR="$PROJECT_ROOT/runs/relax-L8"
MODEL_PATH="$PROJECT_ROOT/data/model/2023-12-03-mace-128-L1_epoch-199.model"

ATTEMPTS_PER_FORMULA=1000
MAX_WORKERS=20
OMP_THREADS=2
MKL_THREADS=1
CHUNK_SIZE=1
OPTIMIZER="FIRE"
FMAX=0.1
MAX_ITERATIONS=200
PRESSURE_GPA=0.001
CANDIDATE_TIMEOUT=600

cd "$PROJECT_ROOT"
source "$ACTIVATE_SCRIPT"

if [[ -f "$RUN_DIR/run.json" ]]; then
  # 续算只改变并发；模型、线程、预算等已冻结，更改这些参数需要新 RUN_DIR。
  exec matcsg resume "$RUN_DIR" --workers "$MAX_WORKERS" "$@"
fi

exec matcsg run \
  --csv "$CSV_PATH" \
  --input-candidates "$INPUT_DIR" \
  --output-dir "$OUTPUT_DIR" \
  --run-dir "$RUN_DIR" \
  --num-structures "$ATTEMPTS_PER_FORMULA" \
  --backend symmetrix \
  --model "$MODEL_PATH" \
  --optimizer "$OPTIMIZER" \
  --fmax "$FMAX" \
  --max-iterations "$MAX_ITERATIONS" \
  --pressure "$PRESSURE_GPA" \
  --candidate-timeout "$CANDIDATE_TIMEOUT" \
  --workers "$MAX_WORKERS" \
  --omp-threads "$OMP_THREADS" \
  --mkl-threads "$MKL_THREADS" \
  --chunk-size "$CHUNK_SIZE" \
  "$@"
