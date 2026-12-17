# CryoXplorer

[User tutorial](docs/README.md) · [中文教程](docs/README.zh-CN.md) · [Development records](reports/README.md)

[Browser workbench](docs/workbench.md) · [图形工作台](docs/workbench.zh-CN.md) · [开发与维护](docs/workbench-maintenance.zh-CN.md) · [试用版验证记录](docs/workbench-validation.zh-CN.md)

CryoXplorer runs crystal-structure generation, relaxation, and reference matching through the `cryox` command.
It supports single compositions, CSV batches, local execution, and Slurm jobs.
An explicit [task configuration](reports/design/task-contract.md) also supports independent task IDs and Generator-declared
conditions; AIRSS and TCSP remain formula-only, while MatterGen and CrystalFlow can sample variable compositions.

## Features

- **AIRSS:** generate random structures with external AIRSS `buildcell` through AIRSSpy.
- **TCSP:** generate a finite, ordered candidate library using template substitution and local BERTOS inference.
  This adapts third-party research from the University of South Carolina; see [attribution and citations](docs/references.md#tcsp-20-template-based-crystal-structure-prediction).
- **PyXtal:** generate fixed-composition atomic crystals with a specified space group on CPU;
  install the optional `pyxtal` extra and use the [example configuration](examples/generators/pyxtal.yaml).
- **MatterGen / CrystalFlow:** unrelaxed model samples in independent Python environments through the existing
  [external Generator runtime](reports/design/generator-runtime.md). See [model generation setup](docs/usage.md#external-model-generators).
- **Relaxation:** Symmetrix, ASE/MACE, and torch-sim presets using a local model checkpoint.
- **Evaluation:** rank converged structures and match committed candidates against local reference structures.
- **Run management:** separate structure outputs from control records; inspect progress and resume interrupted runs.
- **Generator runtime:** optional [independent generation resources and Python](reports/design/generator-runtime.md); existing commands need no changes.

This is a source-checkout workflow, not a complete bundled scientific environment.
Installing CryoXplorer does **not** install AIRSS, AIRSSpy, relaxation backends, model weights, or TCSP data.
Start with Linux and CPU execution. Other operating systems and fresh-machine installations have not been validated.
MatterGen supports unconditional and chemical-system generation; CrystalFlow supports fixed-cell CSP and unconditional
DNG. They require separately prepared local weights and CUDA environments, not the Core Python environment.

## Requirements and installation

Use Python **3.12 or newer**. Linux is the exercised platform; local execution uses Linux CPU-affinity and process APIs.
Run these commands inside a source checkout obtained from the maintainers:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
cryox --version
cryox --help
```

The base dependencies are ASE, `mp-api`, pandas, pymatgen, Rich, and PyYAML.
Use `python -m pip install -e '.[tcsp]'` for the declared TCSP Python dependencies;
its database, CIF templates, tokenizer, and model still need separate preparation.

Follow the [installation guide](docs/installation.md) before running a generator or relaxation.
A verified public clone URL and a clean-machine dependency recipe remain release prerequisites;
this guide does not assume a renamed GitHub repository or a PyPI release exists.

## Quick Start: one AIRSS candidate

**Prerequisite:** install AIRSS `buildcell` and an AIRSSpy `ap` executable with the required workflow commands.
No relaxation model is needed for this example.

```bash
command -v buildcell
command -v ap
ap run search --help

work=$(mktemp -d)
cryox run \
  --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell \
  --generate-only --num-structures 1 \
  --output-dir "$work/outputs/si-generation" \
  --run-dir "$work/runs/si-generation"

cryox status "$work/runs/si-generation" --json
```

Use fresh run and output directories. This requests one generation attempt, not a guaranteed successful structure.
An initial structure is saved under `$work/outputs/si-generation/Si/generation/` when generation succeeds.
The explicit seed makes the generation constraints visible and reproducible as an input file.

For template, symmetry-constrained and model-based generation, start with the
[input checklist](examples/01-prepare-inputs/README.md), then choose a [Generator example](examples/02-generate/README.md).

## Common commands

| Task | Command |
|---|---|
| Generate or generate and relax | `cryox run --help` |
| Inspect a run | `cryox status "$work/runs/si-generation" --json` |
| Watch progress | `cryox status "$work/runs/si-generation" --watch` |
| Resume the same frozen run | `cryox resume "$work/runs/si-generation" --workers 1` |
| Match initial and relaxed structures | `cryox match --help` |
| Rank converged results | `cryox select --help` |
| Prepare local references | `cryox dataset build --help` |
| Build a reference benchmark | `cryox benchmark --help` |

Without `--backend`, `cryox run` generates structures only; `--generate-only` is an optional explicit declaration.
For generation plus relaxation, explicitly provide `--backend` and the local model described in the
[usage guide](docs/usage.md#2-generate-and-relax).

## Counts and results

- AIRSS `--num-structures N`: at most **N attempts per formula**, including failed attempts; default: 1.
- TCSP `--num-structures N`: retain at most **N candidates per formula** from the native library; default: all.
  Fewer candidates can be available. `inputs_exhausted` is normal when that library is exhausted.
- `--topn` controls TCSP template-formula selection, not the requested candidate count.
- `DONE` means the run met its stopping condition; it does not mean every candidate converged or matched.

Structures are saved under `--output-dir`; run configuration, records, and progress live under `--run-dir`.
Default directories are `TASK_ROOT/outputs/RUN_ID` and `TASK_ROOT/runs/RUN_ID`, sharing the manifest ID.
`TASK_ROOT` is each CSV's actual parent, otherwise an explicit AIRSS seed's actual parent, otherwise the launch
directory. Repeated `--csv` inputs create independent runs, executed sequentially locally. Explicit output/control
paths are exact for one run; for multiple CSVs they are containers with one `RUN_ID` child per CSV.
Existing runs are never implicitly resumed. Use the printed control path with `status`, `resume`, and `match`.

```text
outputs/example/Si/
  generation/<candidate>.cell
  relax/<backend>/<run_id>/
    <candidate>.res
    fail/
    ap.log
runs/example/
  run.json
  Si/records/a00000001.json
  Si/progress.json
```

Pure generation creates no relaxation directory. Formula runs use schema 3, explicit task runs use schema 4, and both publish one initial structure per candidate;
old schema runs are not supported by the current execution/evaluation path.

## Documentation

- [References and attribution](docs/references.md): third-party scientific methods, provenance and citation guidance.
- [Installation](docs/installation.md): external software, TCSP resources, models, and environment checks.
- [Usage](docs/usage.md): generation, relaxation, CSVs, matching, Slurm, outputs, and recovery.
- [Troubleshooting records](reports/fixes/troubleshooting-fixes.md): existing technical notes, partly in Chinese.
- [Architecture](reports/design/architecture-evolution.md): existing developer documentation.
- [Historical README](reports/archive/docs/archive/README.md): the original text, preserved verbatim and not current instructions.
- [TCSP third-party notice](src/cryoxplorer/generation/tcsp/LICENSE-TCSP.txt).
