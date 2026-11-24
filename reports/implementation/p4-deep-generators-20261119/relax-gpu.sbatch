#!/bin/bash
set -uo pipefail
cd /home/taokuijun/cryoxplorer
r=/home/taokuijun/cryoxplorer/reports/implementation/p4-deep-generators-20261119
export PYTHONPATH=/home/taokuijun/cryoxplorer/src PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 HF_HUB_OFFLINE=1
out="$r/relax-$SLURM_JOB_ID"
mkdir "$out"
for mode in mg-chemical cf-csp; do
 /home/taokuijun/.Structure-search/bin/python -m cryoxplorer run --task-config "$r/$mode-task.yaml" --num-structures 3 --chunk-size 3 --workers 1 --omp-threads 1 --mkl-threads 1 --backend symmetrix --model /home/taokuijun/cryoxplorer/data/model/2023-12-03-mace-128-L1_epoch-199.model --ap-executable /home/taokuijun/.Structure-search/bin/ap --candidate-timeout 300 --no-progress --run-dir "$out/$mode/run" --output-dir "$out/$mode/outputs" > "$out/$mode.log" 2>&1
 echo "$mode exit=$?" | tee -a "$out/status.txt"
 sha256sum "$out/$mode/run/$mode/generation.log" > "$out/$mode-before.sha256"
 /home/taokuijun/.Structure-search/bin/python -m cryoxplorer resume "$out/$mode/run" --no-progress >> "$out/$mode.log" 2>&1
 echo "$mode resume=$?" | tee -a "$out/status.txt"
 sha256sum "$out/$mode/run/$mode/generation.log" > "$out/$mode-after.sha256"
done
