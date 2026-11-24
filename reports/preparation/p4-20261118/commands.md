# P4 command record

Started 2026-11-18. Commands below target only newly prepared paths. All `uv`
installs and network operations were executed with filesystem/network approval.
No Conda command was executed. Shell exit codes and subsequent retries are
recorded in the preparation report; download progress and installer output are
in the adjacent log files.

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/microsoft/mattergen.git /home/taokuijun/packages/mattergen
# In /home/taokuijun/packages/mattergen:
GIT_LFS_SKIP_SMUDGE=1 git checkout 92423660a8bd70e83679086e88f88596d484dc16
GIT_LFS_SKIP_SMUDGE=1 git clone --branch v1.0.1 https://github.com/ixsluo/CrystalFlow.git /home/taokuijun/packages/crystalflow
uv venv --python 3.10 /home/taokuijun/packages/.mattergen
uv venv --python 3.11 /home/taokuijun/packages/.crystalflow
# In the MatterGen directory (uses its official tool.uv.sources):
uv pip install --python /home/taokuijun/packages/.mattergen/bin/python -e /home/taokuijun/packages/mattergen
# First install timed out; retry with reusable uv cache:
UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=4 uv pip install --python /home/taokuijun/packages/.mattergen/bin/python -e /home/taokuijun/packages/mattergen
uv pip install --python /home/taokuijun/packages/.crystalflow/bin/python torch==2.3.1 torchvision==0.18.1 torchaudio==2.3.1 --index-url https://download.pytorch.org/whl/cu121
uv pip install --python /home/taokuijun/packages/.crystalflow/bin/python torch_geometric==2.5.3 pyg_lib torch_scatter torch_sparse torch_cluster torch_spline_conv --find-links https://data.pyg.org/whl/torch-2.3.0+cu121.html
curl -fL --retry 2 --connect-timeout 20 --max-time 900 -o /home/taokuijun/packages/mattergen/checkpoints/mattergen_base/checkpoints/last.ckpt.download https://media.githubusercontent.com/media/microsoft/mattergen/92423660a8bd70e83679086e88f88596d484dc16/checkpoints/mattergen_base/checkpoints/last.ckpt
curl -fL --retry 2 --connect-timeout 20 --max-time 900 -o /home/taokuijun/packages/mattergen/checkpoints/chemical_system/checkpoints/last.ckpt.download https://media.githubusercontent.com/media/microsoft/mattergen/92423660a8bd70e83679086e88f88596d484dc16/checkpoints/chemical_system/checkpoints/last.ckpt
curl -fL --retry 2 --connect-timeout 20 --max-time 1200 -o /home/taokuijun/packages/crystalflow/ckpt-v1.0.0.zip.download https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip
curl -fL --connect-timeout 15 --max-time 45 https://api.github.com/repos/ixsluo/CrystalFlow/releases/tags/v1.0.0-alpha.1 -o reports/preparation/p4-20261118/crystalflow-release.json
sinfo -h -o '%P %a %l %G'
sinfo -N -h -o '%N %P %t %G'
squeue -h -u taokuijun -o '%i %P %T %j'
sacctmgr -n -P show assoc user=taokuijun format=Account,Partition,QOS
scontrol show partition gpu
scontrol show node gn01
scontrol show node gn02
```

GPU tests use `gpu-tests.sbatch` and `verify_generation.py`, a standalone
upstream-API test, not a CryoXplorer Adapter. It refuses to run without
`SLURM_JOB_ID` and working CUDA. CrystalFlow's native dataset, loader and
`diffusion()` are used directly; endpoint conversion is serial, without the
CLI's unbounded `p_map` worker pool. No upstream source is patched.

## Subsequent retries and validation

The long-running MatterGen retry was stopped using SIGTERM on its confirmed
PID, then restarted with `uv -v` for diagnostics. The diagnostic install was
also stopped after identifying stalled TUNA mirror requests. Successful
MatterGen installation used the following command from its source directory:

```bash
UV_HTTP_TIMEOUT=120 UV_CONCURRENT_DOWNLOADS=4 uv -v pip install \
  --default-index https://pypi.org/simple \
  --python /home/taokuijun/packages/.mattergen/bin/python -e /home/taokuijun/packages/mattergen
```

The failed first CrystalFlow Torch retry used `UV_HTTP_TIMEOUT=300` and
`UV_CONCURRENT_DOWNLOADS=4` with the original Torch command above. Successful
installation pinned the same official CUDA wheels while taking dependencies
from official PyPI:

```bash
UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=2 uv pip install \
  --default-index https://pypi.org/simple --python /home/taokuijun/packages/.crystalflow/bin/python \
  'torch @ https://download.pytorch.org/whl/cu121/torch-2.3.1%2Bcu121-cp311-cp311-linux_x86_64.whl' \
  'torchvision @ https://download.pytorch.org/whl/cu121/torchvision-0.18.1%2Bcu121-cp311-cp311-linux_x86_64.whl' \
  'torchaudio @ https://download.pytorch.org/whl/cu121/torchaudio-2.3.1%2Bcu121-cp311-cp311-linux_x86_64.whl' 'numpy<2'
```

The first PyG retry still chose a source distribution; the next command used
the exact cp311 Linux wheels confirmed in `pyg-torch23-cu121.html`:

```bash
UV_HTTP_TIMEOUT=120 uv pip install --default-index https://pypi.org/simple \
  --python /home/taokuijun/packages/.crystalflow/bin/python torch_geometric==2.5.3 \
  'pyg_lib @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/pyg_lib-0.4.0%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_cluster @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_cluster-1.6.3%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_scatter @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_scatter-2.1.2%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_sparse @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_sparse-0.6.18%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_spline_conv @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_spline_conv-1.2.2%2Bpt23cu121-cp311-cp311-linux_x86_64.whl'
UV_HTTP_TIMEOUT=120 UV_CONCURRENT_DOWNLOADS=4 uv pip install --default-index https://pypi.org/simple \
  --python /home/taokuijun/packages/.crystalflow/bin/python \
  -c reports/preparation/p4-20261118/crystalflow-constraints.txt \
  lightning==2.3.2 finetuning_scheduler hydra-core omegaconf python-dotenv wandb swanlab rich \
  p_tqdm pymatgen pyxtal smact matminer einops chemparse torchdyn 'setuptools<81'
```

The three initial curl processes were terminated after confirming their PIDs.
Each asset was retried with `curl -fL --continue-at - --connect-timeout 30
--max-time 7200` and its original URL/output path. After the CrystalFlow
HTTP/2 interruption, `--http1.1` was added. One further HTTP/1.1 continuation
was needed after transfer closure; no restart of the partial ZIP was used.
`verify_assets.py` was first run while the ZIP was incomplete: it validated
both MatterGen checkpoints and correctly refused the partial ZIP. Running it
again after download validated ZIP size, official SHA256 and CRC, and
extracted only the two selected model directories. These operations wrote
only newly prepared official-source paths and this report directory.

```bash
python3 reports/preparation/p4-20261118/verify_assets.py
uv pip freeze --python /home/taokuijun/packages/.mattergen/bin/python
uv pip check --python /home/taokuijun/packages/.mattergen/bin/python
# The environment and checkpoint probes use OMP_NUM_THREADS=1,
# OPENBLAS_NUM_THREADS=1, MKL_NUM_THREADS=1, HF_HUB_OFFLINE=1,
# PYTHONDONTWRITEBYTECODE=1; checkpoint probes also use MPLCONFIGDIR=/tmp/p4-mpl.
/home/taokuijun/packages/.mattergen/bin/python reports/preparation/p4-20261118/probe_environment.py
/home/taokuijun/packages/.mattergen/bin/python -c 'from mattergen.scripts.generate import main; print("MatterGen native generation import OK")'
# From the MatterGen source directory, once per model directory:
/home/taokuijun/packages/.mattergen/bin/python \
  /home/taokuijun/cryoxplorer/reports/preparation/p4-20261118/check_model_load.py \
  mattergen /home/taokuijun/packages/mattergen/checkpoints/mattergen_base \
  /home/taokuijun/cryoxplorer/reports/preparation/p4-20261118/mattergen-base-load.json
# Repeat the preceding command with chemical_system and mattergen-chemical-load.json.
sbatch --test-only reports/preparation/p4-20261118/gpu-tests.sbatch
sbatch --test-only --gres=gpu:4090:1 reports/preparation/p4-20261118/gpu-tests.sbatch
sbatch --test-only --gres=gpu:a5000:1 reports/preparation/p4-20261118/gpu-tests.sbatch
```

Final installation and actual allocation attempt:

```bash
uv pip install --python /home/taokuijun/packages/.crystalflow/bin/python -e /home/taokuijun/packages/crystalflow
uv pip freeze --python /home/taokuijun/packages/.crystalflow/bin/python
uv pip check --python /home/taokuijun/packages/.crystalflow/bin/python
# Same bounded CPU/thread environment as the MatterGen probe:
/home/taokuijun/packages/.crystalflow/bin/python reports/preparation/p4-20261118/probe_environment.py
# Source script imports (no main()/sample() invocation):
PROJECT_ROOT=/home/taokuijun/packages/crystalflow /home/taokuijun/packages/.crystalflow/bin/python \
  -c 'import sys; sys.path.insert(0,"/home/taokuijun/packages/crystalflow/scripts"); import sample, generation; print("CrystalFlow CSP and DNG native imports OK")'
# From the CrystalFlow source directory, once per CSP-mp-20 and DNG-mp-20:
/home/taokuijun/packages/.crystalflow/bin/python \
  /home/taokuijun/cryoxplorer/reports/preparation/p4-20261118/check_model_load.py \
  crystalflow /home/taokuijun/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20 \
  /home/taokuijun/cryoxplorer/reports/preparation/p4-20261118/crystalflow-csp-load.json
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-native-generation \
  bash /home/taokuijun/cryoxplorer/reports/preparation/p4-20261118/gpu-tests.sbatch
```

The srun command exited 1: job 628185 could not obtain resources (`Requested
nodes are busy`). No generation script ran and no GPU result is claimed.
Python syntax checks covered all four `.py` files here; `bash -n` checked
`gpu-tests.sbatch`. These are syntax checks, not inference tests.
Final read-only `squeue -h -u taokuijun -o '%i %P %T %j'` returned empty.
Upstream `git status --short` showed only installed/downloaded artifacts;
CryoXplorer `git diff --name-only` returned empty. The pre-existing untracked
P4 design directory was preserved, and the preparation directory is new.
