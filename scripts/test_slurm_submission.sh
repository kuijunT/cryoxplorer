#!/bin/bash

#SBATCH -J test_node
#SBATCH
#SBATCH --qos=normal
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --time=00:30:00

echo "当前节点: $(hostname)"
echo "可用CPU数: $(nproc)"
free -h
sleep 600
