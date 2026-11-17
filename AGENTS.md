# Repository Instructions

## Scope and Completion

- Keep project changes inside `/home/taokuijun/cryoxplorer/` unless the user explicitly names another target.
- Preserve unrelated work in the existing worktree.
- For an implementation request, continue through the requested change, affected validation, and required documentation updates before handing off.
- Ask only when a missing choice would materially change the result or an irreversible action needs authorization.

## Code Style

- Follow the surrounding style and keep lines within 120 characters where practical.
- Keep short calls and collections on one line when readable; avoid unnecessary wrapping.
- Prefer direct code over extra abstractions. Small, cohesive functions do not need splitting.
- Do not reformat unrelated code.

## Project Documentation

Read and update only the documentation relevant to the task:

- `docs/architecture-evolution.md` for architecture, module boundaries, data flow, workflow, and major design decisions.
- `docs/troubleshooting-fixes.md` for reproducible runtime, configuration, or environment problems. Record the symptom, evidence, root cause, fix, verification, and remaining risk.
- `docs/module-change-history.md` for API, schema, CLI, default behavior, output format, or module responsibility changes. Record the date or task ID, affected files, change summary, and compatibility impact.

Do not document formatting-only edits, comments, or temporary debugging. Keep durable records concise.

## Verification

- Run the smallest meaningful checks for the affected behavior.
- Local unit tests use disposable fixtures and have no production access. Run affected tests, fix failures caused by the requested change, and rerun them without asking for approval at each step.
- Broaden testing only when failures, cross-module impact, or unresolved uncertainty justify it.
- Report changed files, validation performed, documentation updates, and any remaining risk.

## Architecture and Extension Guidelines (Unified Workflow)

- The main execution flow is `CLI -> local/Slurm executor -> shared formula worker -> workflow -> AP -> records`.
- `workflow.py` handles only the formula loop, stopping conditions, and workspace recovery. Do not introduce a generic DAG or a separate stage state machine.
- `ap.py` manages bounded AP subprocesses, logging, and exit/divergence monitoring. Do not reimplement AIRSS, optimizers, or calculators.
- `records.py` handles candidate validation, atomic commits, and progress reconstruction. Result JSON files are the authoritative commit records; progress files are caches.
- The generation registry selects only algorithm-specific preparation logic. Import new algorithms lazily, and do not add algorithm-specific branches to CLI or Slurm execution.
- Relaxation configuration centralizes presets, parameter validation, and thread environment settings. Do not place Slurm logic, publication logic, or execution loops inside presets.
- Each formula must have only one writer at a time. A task succeeds only when its configured stopping conditions are satisfied; an AP exit code of 0 does not imply convergence.
- Search, frozen-candidate replay, and fixed-count generation must share the same worker and execution loop. Do not recreate the old plan/shard/chunk publication system.
- Local/Slurm execution parameters must not change a candidate's scientific identity. Preserve model/template/input hashes and effective parameters in the records.
- Preserve logical CPU slot allocation, process cleanup, complete result validation, model immutability checks, and SIGTERM recovery tests.
- Preserve all historical structures and records unchanged. New schema-3 runs use input_path/input_sha256 only; do not create public generation-orig directories or resume old runs.
- Preserve the structure output layout `formula/{generation,relax/backend/run_id}` and original AIRSS filenames. Use `attempt` only as an internal counter.
- `--output-dir` specifies the structure root directory, while `--run-dir` specifies the control directory (default: `TASK_ROOT/runs/RUN_ID`, alongside `TASK_ROOT/outputs/RUN_ID`). Do not mix candidate outputs with workflow state files again.
- Persist publication intent before publishing structures, and commit the terminal result JSON last. Never overwrite an existing structure without an intent belonging to the current run, except when using the frozen replay library.
- Evaluation must read only committed results from an explicitly specified run. It must not execute generation or relaxation, or select runs based on directory modification times.
- Keep dataset management and reference structure management available offline. Normal formula searches must not require online reference queries.
- Version 0.2 explicitly migrates away from the legacy generation/relaxation APIs and Slurm plan schemas 2/3/4. Convert historical data only through a one-time importer; do not add compatibility dispatch to the main execution path.
- Never delete or overwrite production experimental data. Integration validation requires temporary directories and explicit opt-in; unit tests must use fake executables.
- The current scope excludes new DFT, model training, and iterative generation interfaces.

## Open-Source Reuse and Dependency Management

- Before implementing new functionality, check the existing project code, installed dependencies, and GitHub for mature open-source solutions to avoid reinventing the wheel.
- Prefer actively maintained open-source libraries with stable APIs and compatible licenses over custom implementations of common functionality.
- Before introducing a dependency, evaluate its suitability, maintenance status, compatibility, and dependency overhead. Avoid heavyweight dependencies for trivial functionality.
- If a new dependency must be downloaded or installed, first explain the recommended library, its GitHub repository, intended purpose, and target environment. Obtain user approval before proceeding with installation.
- After approval, install the dependency directly into the specified environment. Never modify global or unrelated environments without explicit authorization.
- Prefer the project's existing package manager for dependency installation, and update the relevant dependency declarations or lock files.
- Use official library APIs directly whenever practical. Avoid unnecessary wrappers, redundant abstractions, or copying large amounts of third-party source code.