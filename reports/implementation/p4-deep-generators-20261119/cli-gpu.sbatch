#!/bin/bash
set -uo pipefail
cd /home/taokuijun/cryoxplorer
r=/home/taokuijun/cryoxplorer/reports/implementation/p4-deep-generators-20261119
export PYTHONPATH=/home/taokuijun/cryoxplorer/src PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 HF_HUB_OFFLINE=1
out="$r/cli-$SLURM_JOB_ID"
mkdir "$out"
for mode in mg-base mg-chemical cf-csp cf-dng; do
 /home/taokuijun/.Structure-search/bin/python -m cryoxplorer run --task-config "$r/$mode-task.yaml" --num-structures 3 --workers 1 --omp-threads 2 --no-progress --run-dir "$out/$mode/run" --output-dir "$out/$mode/outputs" > "$out/$mode.log" 2>&1
 echo "$mode exit=$?" | tee -a "$out/status.txt"
 /home/taokuijun/.Structure-search/bin/python -m cryoxplorer resume "$out/$mode/run" --no-progress >> "$out/$mode.log" 2>&1
 echo "$mode resume=$?" | tee -a "$out/status.txt"
done
