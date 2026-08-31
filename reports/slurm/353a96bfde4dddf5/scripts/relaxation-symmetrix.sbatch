#!/usr/bin/env bash
#SBATCH --signal=B:TERM@60
set -euo pipefail
plan_dir=$1
source /home/taokuijun/.Structure-search/bin/activate
airss_cpus="${SLURM_CPUS_PER_TASK:-1}"
export OMP_NUM_THREADS="$airss_cpus"
export MKL_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
echo "AIRSS task start: job=${SLURM_JOB_ID:-unknown} array=${SLURM_ARRAY_TASK_ID:-unknown} host=$(hostname) phase=relaxation backend=symmetrix"
echo "AIRSS CPU limits: cpus_per_task=${SLURM_CPUS_PER_TASK:-unset} omp=$OMP_NUM_THREADS mkl=$MKL_NUM_THREADS openblas=$OPENBLAS_NUM_THREADS numexpr=$NUMEXPR_NUM_THREADS"
grep "^Cpus_allowed_list:" /proc/self/status || true
worker_args=(--phase relaxation --backend symmetrix --index "${SLURM_ARRAY_TASK_ID}")
[[ "${2:-}" == retry ]] && worker_args+=(--retry-incomplete)
exec python -m airss_benchmark.slurm.cli worker "$plan_dir" "${worker_args[@]}"
