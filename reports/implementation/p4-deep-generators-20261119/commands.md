# MatterGen / CrystalFlow continuation commands

Project: `/home/taokuijun/cryoxplorer`; existing C1 work was retained.
No model download or third-party dependency upgrade was performed.

```bash
sinfo -N -h -o '%N %P %t %G'
squeue -h -u taokuijun -o '%i %P %T %j'
# Native upstream API test; output is in ../p4-20261119/gpu-628579/.
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-native-generation \
  bash /home/taokuijun/cryoxplorer/reports/implementation/p4-20261119/gpu-tests.sbatch
```

After all four native modes exited 0, two new preflight tests were run against the original implementation:

```bash
PYTHONPATH=src /home/taokuijun/.Structure-search/bin/python -m pytest -q tests/unit/test_deep_generators.py
```

Both initially failed (`DID NOT RAISE`); `preflight-before.log` preserves the evidence. Only then were the
default-False descriptor flag and existing-mode preflight checks added. Replay still short-circuits first.

```bash
uv pip install --no-deps --no-build-isolation --python /home/taokuijun/packages/.mattergen/bin/python \
  /home/taokuijun/cryoxplorer/external/generators
uv pip install --no-deps --no-build-isolation --python /home/taokuijun/packages/.crystalflow/bin/python \
  /home/taokuijun/cryoxplorer/external/generators
```

Both installed only `cryoxplorer-generators==0.1.0`. The four resource YAMLs and task YAMLs alongside this file
contain the actual source, model, external Python and environment-inventory paths. Inventories from the earlier
preparation were reused, not overwritten. Core compares their declared dependency versions at inference time.

```bash
PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /home/taokuijun/.Structure-search/bin/python \
  -m pytest -q tests/unit/test_deep_generators.py tests/unit/test_generation_runtime.py tests/unit/test_external_generator.py
# Expanded new tests, including batch seeds and CELL roundtrip:
PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /home/taokuijun/.Structure-search/bin/python \
  -m pytest -q tests/unit/test_deep_generators.py
```

Actual model inference and CLI tests used separate formal allocations; each command exits if no GPU is immediately available:

```bash
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-cli-generation \
  bash /home/taokuijun/cryoxplorer/reports/implementation/p4-deep-generators-20261119/cli-gpu.sbatch
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-relax-validation \
  bash /home/taokuijun/cryoxplorer/reports/implementation/p4-deep-generators-20261119/relax-gpu.sbatch
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:10:00 \
  --immediate=5 --job-name=p4-formula-validation \
  bash /home/taokuijun/cryoxplorer/reports/implementation/p4-deep-generators-20261119/shortcut-gpu.sbatch
```

The scripts record every run/resume exit code in fresh `JOB_ID` directories, preserve model files and use ordinary
CLI control/output separation. Native and pure CLI modes each include four separate checkpoints. Relaxation checks
chemical_system/CSP (three candidates each); the shortcut checks unreduced formula input and default count one.

```bash
CRYOX_RUN_PYXTAL_INTEGRATION=0 CRYOX_RUN_AP_INTEGRATION=0 \
  CRYOX_RUN_TCSP_EXPORT_INTEGRATION=0 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=0 \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /home/taokuijun/.Structure-search/bin/python \
  -m pytest tests --import-mode=importlib -q -ra -p no:cacheprovider \
  --junitxml=reports/implementation/p4-deep-generators-20261119/full-results.xml
uv pip check --python /home/taokuijun/packages/.mattergen/bin/python
uv pip check --python /home/taokuijun/packages/.crystalflow/bin/python
git diff --check
```

The final independent-environment checks passed (265 and 184 packages); no GPU jobs remained in final squeue.
The earlier C1 full suite was 589 passed / 8 skipped; this continuation added ten tests, yielding 599 / 8.
These totals do not include the separately executed actual GPU/API/CLI runs. Real cancellation was not exercised;
existing supervised-process cancellation/fault recovery tests passed with fake samplers in the regression suite.
