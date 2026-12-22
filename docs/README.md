# MATCSG user guide

**English** · [简体中文](README.zh-CN.md) · [Project home](../README.md)

**MATCSG 1.0.0** · [Install the compute core](installation.md#1-python-environment-and-project) · [Generate and match NaCl](cli-parameters.md#example) · [Offline bilingual parameter reference](cli-parameters.html)

Explore the interface in demo mode, or run the PyXtal CPU example for a real local calculation. Both paths work without a GPU or relaxation weights.

## Start with the workbench

[Open a release archive](workbench.md#open-the-offline-client) or [launch from source](installation.md#run-the-workbench-from-source). Choose **EN → Explore demo mode** to [try a search](workbench.md#try-a-search) with simulated data. You can compare structures and inspect resource curves without an SSH account, a model or a compute allocation.

[Workbench guide](workbench.md) · [Windows desktop quick start](../desktop/README.md#windows-quick-start) · [Workspace preview](images/workbench-en.png) · [Resource monitor](images/workbench-resources-en.png)

| I want to… | Where to start |
| --- | --- |
| Prepare for a real calculation | [Install the Linux Agent](workbench.md#prepare-linux-for-real-calculations), check [method requirements](installation.md) and [register a workspace, models and profiles](workbench.md#register-resources-on-the-computing-host). |
| Install MatterGen or CrystalFlow | [Connect an existing environment, install from scratch or add models](generator-installation.md). |
| Choose a generation target | [Enter material properties, Wyckoff sites and sampling controls](generation-controls.md) or [inspect the sample runs (中文)](validation/generator.zh-CN.md). |
| Set the relaxation pressure | [Check when zero pressure fixes the cell](workbench.md#external-pressure-and-cell-relaxation) and [identify the AIRSSpy and model runtime versions](installation.md#airsspy-and-zero-pressure-relaxation). |
| Choose where jobs run | [Connect to local Linux, a remote SSH host or Slurm](workbench.md#connect). Check the login node and compute nodes separately. |
| Create or manage an experiment | [Enter formulas, configure a batch, submit, stop or resume](workbench.md#run-and-recover-an-experiment). Use **Register a run** for read-only access to existing CLI results. |
| Understand resource usage | [Read the CPU, memory, GPU and VRAM plots and export a report](workbench.md#read-the-resource-report). |
| Inspect results | [Filter by enthalpy, compare 3D structures and export candidates](workbench.md#analyze-and-export). |
| Troubleshoot or change versions | [Inspect logs, back up user data, upgrade or roll back](workbench.md#logs-upgrades-and-rollback). |

## Command-line lessons

[Install the Linux CLI](installation.md#1-python-environment-and-project) and open the [CLI guide](usage.md) or the [parameter reference](cli-parameters.md). To analyze recorded results without a generator or model, start with the offline case in lesson 4.

1. [Prepare inputs and a fresh workspace](../examples/01-prepare-inputs/README.md)
2. [Generate structures with five generators](../examples/02-generate/README.md)
3. [Relax fresh or existing candidates](../examples/03-relax/README.md)
4. [Analyze matches offline and rank converged structures](../examples/04-analyze/README.md)

[Interactive notebook in Chinese](../tests/structure_search_walkthrough.ipynb) · [Scientific references and credits](references.md)

## Development and maintenance

[Reference model environments](maintenance/model-environments.md) · [Slurm validation (中文)](validation/workbench-slurm.zh-CN.md)

[Architecture and tests (中文)](maintenance/workbench.zh-CN.md) · [Offline packaging (中文)](maintenance/workbench.zh-CN.md#构建离线包) · [Trial validation (中文)](validation/workbench.zh-CN.md) · [Changelog](../CHANGELOG.md)

[Design and interfaces](design/README.md) · [Archived development and troubleshooting notes](../CHANGELOG.md)
