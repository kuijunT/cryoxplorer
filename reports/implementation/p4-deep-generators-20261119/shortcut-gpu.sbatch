#!/bin/bash
set -eu
cd /home/taokuijun/cryoxplorer
export PYTHONPATH=/home/taokuijun/cryoxplorer/src OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
r=/home/taokuijun/cryoxplorer/reports/implementation/p4-deep-generators-20261119
/home/taokuijun/.Structure-search/bin/python -m cryoxplorer run --generator crystalflow --generator-config "$r/cf-csp.yaml" --formula Na4Cl4 --workers 1 --omp-threads 2 --no-progress --run-dir "$r/shortcut-$SLURM_JOB_ID/run" --output-dir "$r/shortcut-$SLURM_JOB_ID/outputs"
