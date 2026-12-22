# MATCSG

**English** · [简体中文](README.zh-CN.md)

MATCSG is a scientific workbench for high-throughput crystal structure search, relaxation, screening, and visualization, supporting local computing, remote servers, and Slurm clusters.

**MATCSG 1.0.0**　The Windows x64 desktop package includes a browser launcher and the Linux compute agent.

This release ships as `MATCSG-1.0.0-windows-desktop-x86_64.zip`. Connect to the matching agent and [configure each generator once](docs/workbench.md#share-one-profile-across-models). Choose a Python environment and project folder to [detect weights and the inventory](docs/generator-installation.md).

[Try the demo](#try-the-demo) · [Installation](docs/installation.md) · [User guide](docs/README.md) · [Command line](#command-line) · [Release notes](CHANGELOG.md)

**Upgrading**　Use `matcsg` on the computing host and `matcsg-client` for the standalone workbench. Read [Preferences and historical experiments](docs/workbench.md#migration) before switching. Keep existing jobs in their original environment.

![Demo workspace showing recent searches, a CaTiO3 supercell, the enthalpy distribution and candidate counts](docs/images/workbench-en.png)

## Try the demo

Ask the maintainer for a release archive and `SHA256SUMS`, or [run the browser workbench from source](docs/installation.md#run-the-workbench-from-source). [Check the archive](docs/workbench.md#open-the-offline-client) and extract the entire folder.

| Your computer | Archive suffix (including other builds) | Launch |
| --- | --- | --- |
| Windows x64 · desktop (recommended) | `windows-desktop-x86_64.zip` | Double-click `MATCSG.exe`. Keep `_runtime` beside it. |
| Windows x64 · browser | `windows-x86_64.zip` | Double-click `MATCSG.cmd` and keep the terminal open. |
| Linux x86-64 · browser | `linux-x86_64.tar.gz` | Run `./MATCSG` from the extracted folder. |

The [Windows desktop application](desktop/README.md#windows-quick-start) requires WebView2 and .NET Framework. Windows builds are unsigned and await native Windows verification.

1. On first launch, select **EN** in the upper right, then **Explore demo mode**. The demo uses synthetic data and needs no server, models or cluster allocation.
2. In **All experiments**, click an experiment name. Open **Analysis**, select a composition and set **Top N** to 3. Select a candidate and choose **View** to compare the initial and relaxed structures in 3D.
3. Open **Resources** in that experiment to inspect the simulated usage curves, or [create a batch search](docs/workbench.md#try-a-search).

[Experiment details](docs/workbench.md#manage-experiments-and-open-a-run) remember your last tab and candidate. Restore one or more experiments from the [recycle bin](docs/workbench.md#recycle-restore-or-permanently-delete). [Grouped output folders](docs/workbench.md#compare-server-folders-and-zip-layouts) are available for new independent tasks.

## From a formula to a shortlist

| Step | What you can do |
| --- | --- |
| Generate | Choose a method, enter systems or task conditions, and review generation settings or apply a parameter template. |
| Relax | Choose a model, optimizer, force tolerance and pressure. Reuse saved candidates for a second stage. |
| Manage | Follow each system in a batch, inspect logs, stop or resume a run, or register an existing CLI run for read-only analysis. |
| Monitor | Inspect the connected node separately from the experiment's CPU, memory, GPU and VRAM usage. Export a CSV report with timings and resource totals. |
| Screen | Rank verified converged candidates within the same experiment, task and composition. Filter by Top N or ΔH in meV/atom. |
| Compare | Rotate initial and relaxed structures side by side, inspect trajectories, match references and export CSV, CELL, RES or CIF with provenance. |

![Simulated CPU, memory, GPU and VRAM history for one experiment](docs/images/workbench-resources-en.png)

The [resource report](docs/workbench.md#read-the-resource-report) tracks verified task processes. GPU utilization shows the busiest observed process. Missing driver data appears as `—`. A completed run (`DONE`) can have zero converged candidates (`CONVERGED`).

In the current source build, AIRSS + Symmetrix searches can [allocate resources automatically](docs/automatic-computing.md). Set a CPU or GPU budget, then skip calibration or compare one real input per system. Manual settings remain the default.

## Methods

| Method | Use |
| --- | --- |
| AIRSS | Random search with `buildcell` and a compatible AIRSSpy `ap` executable |
| [TCSP](docs/references.md#tcsp-20-template-based-crystal-structure-prediction) | Template substitution and local BERTOS inference adapted from University of South Carolina research |
| PyXtal | 3D crystals on CPU with Hall settings, Wyckoff sites, lattice and pair distances |
| MatterGen | Nine checkpoints for unconditional, element, space group, band gap, magnetism, bulk modulus and joint targets |
| CrystalFlow | Four checkpoints for fixed cell counts, pressure, unconditional or formation energy sampling |
| Relaxation | Symmetrix, ASE/MACE or torch_sim with a compatible local model |

In **New experiment**, open **Generation method** to choose from [nine generation methods](docs/workbench.md#choose-a-structure-generation-method). Pin common controls or compare a template before applying it. Review [Slurm resource lists](docs/workbench.md#choose-slurm-resources) and [configure generators and relaxation models](docs/workbench.md#register-resources-on-the-computing-host) for the methods you need. MatterGen and CrystalFlow use [separate GPU environments](docs/installation.md#mattergen-and-crystalflow). Scientific tools, datasets and model weights are supplied separately.

See [controls and examples](docs/generation-controls.md) and [real generation results (中文)](docs/validation/generator.zh-CN.md). Independently evaluate any target property.

## Run a real experiment

[Prepare the Linux host](docs/workbench.md#prepare-linux-for-real-calculations) and verify `matcsg agent --check` there. See [experiment folders, file previews and downloads](docs/workbench.md#find-an-experiment-and-its-files). The client and Agent use protocol 1.

- **Remote Linux or Slurm** — Choose **Connect to a server**, select an SSH alias or enter the host, user and port. Verify the fingerprint in the native SSH dialog on Windows desktop or in the terminal for browser mode. [Select the computing environment](docs/workbench.md#connect) and direct or Slurm execution. Check compute-node resources before a GPU run.
- **Local Linux** — Choose **Compute locally** with `matcsg` available in the launcher's environment.
- **First run** — Start with [one Si attempt](docs/workbench.md#run-and-recover-an-experiment). Check generation before enabling relaxation or expanding the batch.

## Command line

Install the [Linux CLI](docs/installation.md#1-python-environment-and-project) for scripted runs. The CLI and workbench share the same computation core and run records.

### Install the compute core from source

On Linux, activate your Python 3.12+ environment and open the repository root containing `pyproject.toml`.

```bash
python -m pip install -e .
matcsg --version
matcsg run --help
```

For a CPU example without AIRSS or a relaxation model, install `python -m pip install -e '.[pyxtal]'` and [generate and match one NaCl structure](docs/cli-parameters.md#example). Install the [graphical workbench](docs/installation.md#run-the-workbench-from-source) separately.

### Quick start (one AIRSS candidate)

From the repository root with [AIRSS prerequisites](docs/installation.md#2-airss-generator) available, request one generation attempt without a relaxation model.

```bash
work=$(mktemp -d)
matcsg run --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell \
  --generate-only --num-structures 1 \
  --output-dir "$work/outputs/si-generation" \
  --run-dir "$work/runs/si-generation"
matcsg status "$work/runs/si-generation" --json
```

Check the status before looking for a CELL file under `$work/outputs/si-generation/Si/generation/`. Attempts can fail. See [commands and counting rules](docs/usage.md), [worked examples](docs/README.md#command-line-lessons) and the [task configuration](docs/design/task-contract.md).

## How it fits together

```text
Windows desktop or local browser
    ↕ local API v1
Python client · settings, templates and SQLite index
    ↕ local subprocess or SSH
Linux Agent → MATCSG Core → direct execution or Slurm
    ├── runs/       configuration, records and progress
    └── outputs/    generated and relaxed structures
```

The computing host keeps the original results. The client indexes numerical data and retrieves structures on demand.

[All guides](docs/README.md) · [Upgrades and rollback](docs/workbench.md#logs-upgrades-and-rollback) · [Validation history (中文)](docs/validation/workbench.zh-CN.md) · [Maintenance (中文)](docs/maintenance/workbench.zh-CN.md) · [Design and interfaces](docs/design/README.md)

For publications, cite the [methods, software and data](docs/references.md) used in your run. See the [TCSP third-party notice](src/matcsg/generation/tcsp/LICENSE-TCSP.txt).
