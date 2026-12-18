#!/bin/bash
# Submit one benchmark allocation per device, from the repository root.
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --no-requeue
#SBATCH --time=01:45:00
#SBATCH --time-min=00:40:00
set -eo pipefail
umask 077
source /home/taokuijun/.Structure-search/bin/activate
export PYTHONPATH="$PWD/src:$PWD" TMPDIR=/tmp
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
if [[ "$1" == gpu ]]; then
    for cuda in /usr/local/cuda-13.2 /usr/local/cuda /opt/cuda-13.2 /opt/nvidia/hpc_sdk/Linux_x86_64/*/cuda/13.2; do
        if [[ -f "$cuda/lib64/libcudart.so" ]]; then
            export LD_LIBRARY_PATH="$cuda/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
            export PATH="$cuda/bin:$PATH"
            break
        fi
    done
    nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
    python -c 'import ctypes; ctypes.CDLL("libcudart.so")' || {
        find /usr/local /opt/nvidia -name libcudart.so -print 2>/dev/null
        exit 1
    }
fi
srun --cpu-bind=cores python -m scripts.benchmark_compute_stages "$@"
