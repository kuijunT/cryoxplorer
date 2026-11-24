# P4-C implementation commands

All commands run from `/home/taokuijun/cryoxplorer` unless stated otherwise.
Only the explicitly selected Core environment received six new packages; no existing package was upgraded.
MatterGen/CrystalFlow environments and weights were reused, not installed again. No Conda was used.

## Baseline and installation

```bash
git status --porcelain=v1
git rev-parse HEAD
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  /home/taokuijun/.Structure-search/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_generator_registry.py tests/unit/test_shared_export.py tests/unit/test_tasks.py \
  tests/unit/test_external_generator.py tests/unit/test_task_recovery.py tests/unit/test_task_execution.py
uv pip install --dry-run --python /home/taokuijun/.Structure-search/bin/python 'pyxtal==1.1.5'
uv pip install --python /home/taokuijun/.Structure-search/bin/python 'pyxtal==1.1.5'
```

Official PyXtal source/API reviewed: https://github.com/MaterSim/PyXtal and installed 1.1.5 source;
https://pyxtal.readthedocs.io/en/latest/pyxtal.html . Existing P4-A/P4-B remained the implementation basis.

## Targeted and real CPU validation

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  /home/taokuijun/.Structure-search/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_pyxtal_adapter.py
CRYOX_RUN_PYXTAL_INTEGRATION=1 CRYOX_RUN_AP_INTEGRATION=1 \
  PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  /home/taokuijun/.Structure-search/bin/python -m pytest -q -p no:cacheprovider \
  tests/integration/test_pyxtal_workflow.py --basetemp=/tmp/cryox-p4-native-final-20261119
```

For a repeat, choose a **new** basetemp path; pytest owns and clears that directory.
The initial native runs used `/tmp/cryox-p4-native-20261119` and
`/tmp/cryox-p4-native-rerun-20261119`. They exposed new-test mistakes, retained in the logs:
optional extxyz was assumed present, then the generic ASE reader was used for AIRSS RES. The final test uses
the required result_path/result_sha256 and CryoXplorer's existing structure reader. Native relaxation converged
in all three attempts; no application code was changed to mask these test mistakes.
The initial unit run passed a formula subdirectory instead of the run root to freeze_candidates; its four
failures were corrected in the test call, without changing freezing behavior. Final runs are named `*-final.log`.

## GPU prerequisite attempts

The preceding preparation's asset inventory and both source commits were rechecked read-only into
`verified-assets.json`. The original preparation reports were not rewritten. Its standalone upstream test script
was copied into this report directory; the Slurm wrapper changes only its report/output root.

```bash
srun --partition=gpu --gres=gpu:4090:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-native-generation \
  bash /home/taokuijun/cryoxplorer/reports/implementation/p4-20261119/gpu-tests.sbatch
srun --partition=gpu --gres=gpu:a6000:1 --cpus-per-task=4 --mem=20G --time=00:30:00 \
  --immediate=5 --job-name=p4-native-generation \
  bash /home/taokuijun/cryoxplorer/reports/implementation/p4-20261119/gpu-tests.sbatch
squeue -h -u taokuijun -o '%i %P %T %j'
```

Both allocation attempts exited 1, `Requested nodes are busy`. No upstream sampler started. Last squeue output
was empty. To retry later, run either bounded command above, or submit the same script to a formally available
compatible GPU. A successful native result is required **before** adding the corresponding Adapter/mode.

## Full regression and final checks

```bash
CRYOX_RUN_PYXTAL_INTEGRATION=0 CRYOX_RUN_AP_INTEGRATION=0 \
  CRYOX_RUN_TCSP_EXPORT_INTEGRATION=0 CRYOX_RUN_TCSP_WORKFLOW_INTEGRATION=0 \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /home/taokuijun/.Structure-search/bin/python \
  -m pytest tests --import-mode=importlib -q -ra -p no:cacheprovider \
  --junitxml=reports/implementation/p4-20261119/full-results.xml
uv pip check --python /home/taokuijun/.Structure-search/bin/python
uv pip freeze --python /home/taokuijun/.Structure-search/bin/python
PYTHONPATH=src /home/taokuijun/.Structure-search/bin/python -m cryoxplorer run --help
git diff --check
```

All Workflow tests use disposable fixtures. Real PyXtal/AP integration ran in the separate explicit opt-in command,
not in the full fake/mock regression. The report retains the first three generated CELLs, native relaxed RES and
terminal record as evidence snapshots, not relocated resumable runs. See `native-evidence.json` for source paths
and hashes. No historical run or experimental file was modified.
