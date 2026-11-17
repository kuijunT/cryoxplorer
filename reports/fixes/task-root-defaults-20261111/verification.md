# CLI defaults and task-root implementation verification

Date: 2026-11-11. Project: CryoXplorer.

## Scope

- CLI distinguishes omitted backend from explicitly selected relaxation, rejects incompatible flags, and requires
  an explicit backend for frozen replay. Effective relaxation defaults remain in RelaxationConfig.
- One CLI run per CSV; preflight all CSV inputs and target paths before creating any run. Local execution is
  sequential, Slurm submission independent. Completed local failures are aggregated; preparation/submission
  exceptions and interruptions stop the command without deleting earlier runs.
- Default output/control paths share the manifest ID. CSV actual parent has priority over explicit AIRSS seed
  parent, then launch directory. Replay and implicit/YAML seeds do not use the seed anchor.
- Existing explicit single-run paths remain exact; explicit multi-CSV paths are containers. Resume reads frozen
  absolute paths and mode. The direct prepare_run API retains its explicit generate_only mode argument.
- No generator, relaxation, matching, worker, locking, hash or publication algorithm changed. No production
  structures, historical manifests, existing analysis reports, or dependencies modified.

## Commands and results

Commands were executed using `/home/taokuijun/.Structure-search/bin/python` with
`PYTHONDONTWRITEBYTECODE=1`. All test workspaces/cache directories were disposable `/tmp` paths.

Baseline, before code changes:

```bash
python -m pytest tests/unit/test_workflow_cli.py tests/unit/test_output_layout.py \
  tests/unit/test_slurm_workflow.py -q \
  -o cache_dir=/tmp/cryox-baseline-cache --basetemp=/tmp/cryox-defaults-baseline
```

Result: **42 passed**, no existing failures.

Targeted implementation validation:

```bash
python -m pytest tests/unit/test_task_defaults.py tests/unit/test_workflow_cli.py \
  tests/unit/test_output_layout.py tests/unit/test_slurm_workflow.py -q \
  -o cache_dir=/tmp/cryox-change-cache --basetemp=/tmp/cryox-defaults-targeted2
```

Result: **76 passed**. The initial targeted run exposed one obsolete hidden-control-directory expectation;
updated it to assert the new task-root layout, preserving its generation/resume/no-overwrite checks.

Full regression:

```bash
python -m pytest tests/unit -q -o cache_dir=/tmp/cryox-regression-cache \
  --basetemp=/tmp/cryox-defaults-regression
```

Result: **403 passed, 1 warning**, 212.74 seconds. Warning: a TCSP negative composition test intentionally
passes a substitution species absent from its template, triggering pymatgen's existing warning.
The suite includes AIRSS/TCSP fake-executable workflows, replay, matching, Slurm, asset integrity and SIGTERM recovery.

Additional TCSP default-mode check (after removing its explicit generate-only flag):

```bash
python -m pytest tests/unit/test_generator_workflow.py -k local_cli_pure_tcsp_needs_no_ap \
  tests/unit/test_cli.py -q -o cache_dir=/tmp/cryox-tcsp-cache --basetemp=/tmp/cryox-defaults-tcsp
```

Result: **2 passed, 44 deselected**; the filter selects the two TCSP cases, not the CLI tests.

Final CLI/path/help regression command:

```bash
python -m pytest tests/unit/test_task_defaults.py tests/unit/test_workflow_cli.py \
  tests/unit/test_output_layout.py tests/unit/test_slurm_workflow.py tests/unit/test_cli.py -q \
  -o cache_dir=/tmp/cryox-final-cache --basetemp=/tmp/cryox-defaults-final
```

Final result: **80 passed**, 14.46 seconds.

Additional checks: `python -m cryoxplorer.cli run --help`; relative Markdown links in README, installation and
usage guides resolve; `git diff --check` reports no whitespace errors.

## Limitations

No real Slurm submissions, GPU jobs, model downloads, production task resumption, or expensive relaxation runs
were performed. Read-only path/access preflight cannot guarantee that permissions, free space or files remain
unchanged until execution. Existing immutable input validation remains active. Multiple runs have no shared
transaction or rollback, by design; recover each prepared run using its printed absolute control path.
