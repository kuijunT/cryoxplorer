#!/bin/bash
#SBATCH --job-name=p4-native-generation
#SBATCH --partition=gpu
#SBATCH --gres=gpu:a6000:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=20G
#SBATCH --time=00:30:00
#SBATCH --output=/home/taokuijun/cryoxplorer/reports/implementation/p4-20261119/gpu-%j.log
set -uo pipefail
report=/home/taokuijun/cryoxplorer/reports/implementation/p4-20261119
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
export HF_HUB_OFFLINE=1 WANDB_MODE=offline PYTHONDONTWRITEBYTECODE=1
export PROJECT_ROOT=/home/taokuijun/packages/crystalflow
out="$report/gpu-$SLURM_JOB_ID"
mkdir "$out"
nvidia-smi > "$out/nvidia-smi.txt"
failed=0
run_mode() {
    local python_path="$1" mode="$2" model="$3"
    "$python_path" "$report/verify_generation.py" "$mode" "$model" "$out/$mode" > "$out/$mode.log" 2>&1
    local result=$?
    echo "$mode exit=$result" | tee -a "$out/status.txt"
    if [ "$result" -ne 0 ]; then failed=1; fi
}
run_mode /home/taokuijun/packages/.mattergen/bin/python mg-base /home/taokuijun/packages/mattergen/checkpoints/mattergen_base
run_mode /home/taokuijun/packages/.mattergen/bin/python mg-chemical /home/taokuijun/packages/mattergen/checkpoints/chemical_system
run_mode /home/taokuijun/packages/.crystalflow/bin/python cf-csp /home/taokuijun/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20
run_mode /home/taokuijun/packages/.crystalflow/bin/python cf-dng /home/taokuijun/packages/crystalflow/ckpt-v1.0.0/DNG-mp-20
exit "$failed"
