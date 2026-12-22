# MATCSG CLI parameter reference

**English** · [简体中文](cli-parameters.zh-CN.md) · [Offline bilingual reference (HTML)](cli-parameters.html)

MATCSG 1.0.0

<a id="contents"></a>

[Quick Start](#overview) · [Generation](#run) · [Relaxation & Run](#execution) · [Analysis](#analysis)

<a id="overview"></a>

## Quick Start

[简体中文](cli-parameters.zh-CN.md#overview) · [Contents](#contents)

Run `matcsg COMMAND [OPTIONS]` in your Core environment on Linux. Run examples from the repository root.

```bash
matcsg --version
matcsg --help
matcsg run --help
```

<a id="example"></a>

### Generate and match NaCl

Use a Linux host that permits direct CPU jobs, with Core and PyXtal 1.1.5 installed. Run this block from the repository root. It creates a temporary directory and prints its path.

```bash
DEMO=$(mktemp -d)
echo "$DEMO"
matcsg run --generator pyxtal --formula NaCl \
  --generator-config examples/generators/pyxtal-rocksalt.yaml \
  --num-structures 1 --workers 1 \
  --run-dir "$DEMO/run" --output-dir "$DEMO/structures" --dry-run
matcsg resume "$DEMO/run" --workers 1 --no-progress
matcsg status "$DEMO/run" --json
matcsg match --run "$DEMO/run" --stage generation \
  --csv examples/01-prepare-inputs/references.csv --output "$DEMO/matches.csv"
cat "$DEMO/formula_summary.csv"
```

`run --dry-run` saves the plan, `resume` generates one candidate and `match` compares the initial structure to the [reference CIF](../examples/01-prepare-inputs/NaCl.cif). The [PyXtal input](../examples/generators/pyxtal-rocksalt.yaml) fixes the cubic cell at 5.64 Å, space group 225, Na on 4a and Cl on 4b.

> Expect `tasks[0].statuses.GENERATED = 1` in the status JSON and `match_count = 1` in the summary CSV. `converged = 0` is normal for generation alone. To keep the run in Workbench, create `DEMO` inside a registered workspace.

<a id="commands"></a>

### Command reference

| Goal | Command | What it does |
| --- | --- | --- |
| Prepare or run | [`matcsg run`](#run) | Generate, relax or replay a set of structures. |
| Check progress | [`matcsg status`](#resume) · [`matcsg resume`](#resume) | Inspect a run or continue from its saved inputs. |
| Tune resources | [`matcsg calibration`](#calibration) | Inspect or cancel a trial for automatic scheduling. |
| Analyze results | [`matcsg select`](#analysis) · [`matcsg match`](#match) | Rank converged structures or match candidates to reference crystals. |
| Prepare data | [`matcsg dataset build`](#data) · [`matcsg getref`](#getref) · [`matcsg benchmark`](#benchmark) | Build a dataset, resolve references or sample a benchmark. |
| Check the host | [`matcsg agent --check`](#agent) | Print the capabilities of the Workbench agent. |

A flag takes no value. In YAML, write booleans as `true` or `false`.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--help` | flag | Off | Show available options and exit. Use `-h` as the short form, e.g. `matcsg match -h`. |
| `--version` | flag | Off | Print the Core version and exit. Use `matcsg --version` at the top level. |

<a id="workbench"></a>

<details>
<summary>Workbench and CLI defaults</summary>

The CLI and Workbench share a compute engine. To reproduce a setup, match the inputs, sample counts, model files and relaxation settings. Some defaults differ.

| Workbench | CLI equivalent | What to check |
| --- | --- | --- |
| Research systems | `--formula` / `--csv` | Use a formula CSV for `run`. Convert property rows to a [task YAML](#tasks). |
| Model profile | `model_dir` | Workbench can scan one root per generator. In YAML, point to the individual checkpoint directory, e.g. `~/packages/mattergen/checkpoints/dft_band_gap`. |
| Sample count | `--num-structures` | A fresh form starts at 10 per system or task. The CLI defaults to 1 for AIRSS, PyXtal, MatterGen and CrystalFlow. TCSP and replay use the full available pool by default. |
| PyXtal formula units | `formula_units` | New form 4, omitted YAML field 1. Set `formula_units: 4` for the NaCl example. |
| Relaxation | `--backend` | A fresh form enables relaxation if a registered model is available. Turn it off for generation only. In the CLI, omit the backend and relaxation options for generation only. |
| Check parameters | `run --dry-run` | A normal CLI preview saves a run. Workbench preflight and `--auto-optimize --dry-run` only show a plan. |
| Low-enthalpy ranking | `select --top-n N` | If fewer than N structures converged, Workbench shows the available results. `select` reports an error. |
| Register a run | `realpath RUN` | For 3D viewing and ZIP export, register the [control directory](#resume) in Workbench. Registration is read-only. |

> Even with the same scientific settings, independent random samples can differ. Check the saved task conditions and model identity before comparing results.

</details>

<a id="agent"></a>

<details>
<summary>Check the environment · matcsg agent</summary>

Workbench normally starts the agent. Use `--check` in a terminal to inspect the active environment. Redact private paths before sharing the output. This check alone cannot verify GPU execution or model inference.

```bash
matcsg agent --check
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--check` | flag | Off | Print environment information and exit. Without it the agent serves Workbench over standard input and output. |
| `--config` | file | Automatic | Trusted local JSON file. If omitted, the agent checks `MATCSG_AGENT_CONFIG` and then `~/.config/matcsg/agent.json`. |

</details>

<a id="run"></a>

## Generation

[简体中文](cli-parameters.zh-CN.md#run) · [Contents](#contents)

Use `matcsg run` to generate, relax or replay structures. Choose one input source.

```text
matcsg run (--formula FORMULA | --csv FILE | --task-config FILE) [OPTIONS]
```

<a id="generators"></a>

### Generators and sample counts

`--num-structures` applies to each system or task. Three band gaps with `--num-structures 2` request six samples. Failed attempts and rejected structures can reduce the number of usable candidates.

| Generator | Input | Default | Method and count |
| --- | --- | --- | --- |
| [AIRSS](#airss) | `--formula` / `--csv` | `1` | Random search. Maximum attempts, including failures. |
| [PyXtal](#pyxtal) | `--formula` / `--csv` | `1` | Symmetry and site constraints. Requested structures per formula. |
| [TCSP](#tcsp) | `--formula` / `--csv` | All | Prototype substitution. Cap on the ordered pool after substitution. |
| [MatterGen](#mattergen) | `--task-config` | `1` | Diffusion sampling. Requested samples for each condition row. |
| [CrystalFlow](#crystalflow) | `--task-config` | `1` | Flow sampling. Requested samples per task. Fixed CSP inputs keep every atom. |
| [Replay](#relax) | `--input-candidates` | All | Reuse saved structures. Maximum candidates read per formula. |

See the [formula CSV](../examples/01-prepare-inputs/formulas.csv) for the expected columns. A Workbench property CSV uses different columns. Use [task YAML](#tasks) for those targets.

<a id="common"></a>

### Common parameters

Set [`--backend`](#relax) to relax structures. Omit it to generate candidates only. The preview commands use [`--dry-run`](#slurm) to check the plan before starting a job.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--formula` | formula | Choose one | Repeat for several systems in one run, e.g. `--formula Si --formula NaCl`. |
| `--csv` | file | Choose one | UTF-8 CSV with a `formula` column. Each file starts a separate run. Local runs are sequential. Slurm concurrency can add up. |
| `--task-config` | file | Choose one | [Task YAML](#tasks) with generator, model configuration and conditions. Do not combine with generator, seed or replay options below. |
| `--generator` | choice | `airss` | Use `airss`, `pyxtal`, `tcsp`, `mattergen` or `crystalflow`. For explicit tasks, set this in the task file. |
| `--generator-config` | file | Built-in | Algorithm YAML. AIRSS and TCSP have packaged defaults. Supply a file for PyXtal and deep models. |
| `--seed-cell` | file | Template | AIRSS seed in UTF-8. Overrides `seed_cell` in the generator YAML. |
| `--topn` | int | `10` | TCSP only. Screen this many prototype formulas. Must be positive. See [TCSP](#tcsp). |
| `--input-candidates` | directory | None | Replay a library containing `FORMULA/generation/*.cell`. Requires formula input and `--backend`. Omit `--generator-config` and `--topn`. |
| `--generate-only` | flag | Generate only | Explicitly request initial structures only. Conflicts with `--backend`. |
| `--num-structures` | int | By method | Positive count per system or task. See [counting rules](#generators). For replay, omit to use the entire library. |
| `--run-dir` | directory | `ROOT/runs/ID` | Control directory. Holds `run.json`, task states, logs and generation trajectories. Choose a new directory for each run. |
| `--output-dir` | directory | `ROOT/outputs/ID` | Structure files. With multiple CSVs, both directory arguments act as containers and each run adds its own ID. |

> With `--task-config`, omit `--formula`, `--csv`, `--generator`, `--generator-config`, `--seed-cell`, `--topn` and `--input-candidates`. You can still set the sample count, backend and execution resources.

`ID` is a run identifier. `ROOT` is the folder containing the task YAML or CSV. For direct AIRSS formulas with an explicit seed, it is the seed folder. Otherwise it is the launch directory. CLI paths are relative to the launch directory.

<a id="tasks"></a>

<details>
<summary>Task YAML format</summary>

The task file contains one row per target. The generator file holds the shared weights and sampling parameters. This is one row from the [three-gap input](../examples/generators/mattergen/band-gaps.yaml) with [dft_band_gap.yaml](../examples/generators/mattergen/dft_band_gap.yaml).

```yaml
version: 1
generator: mattergen
generator_config: dft_band_gap.yaml
tasks:
  - task_id: gap-02
    generation_mode: property
    conditions: {dft_band_gap: 2.0}
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `version` | int | Required | Use the integer `1`. |
| `generator` | str | Required | One generator per file. Use its lowercase [CLI name](#run). |
| `generator_config` | file | Built-in | Path relative to the task file. A custom configuration is required for PyXtal and both deep generators. |
| `generator_options` | dict | `{}` | For TCSP, e.g. `{topn: 1}`. Leave out for the other generators. |
| `tasks` | list | Required | Nonempty list. Each entry contains exactly the next three keys. |
| `task_id` | str | Required | Unique, 1–128 characters. Begin with an ASCII letter or digit. Remaining characters may also include dots, hyphens, underscores and parentheses. |
| `generation_mode` | choice | Required | Use `formula`, `unconditional`, `chemical_system` or `property` as supported by the selected generator and model. |
| `conditions` | dict | Required | Supply exactly the fields for the selected model. Keep joint targets in one mapping. Use `{}` for unconditional generation. |

Reserved task IDs are `inputs`, `submissions`, `run.json`, `local-execution.json` and `worker.sbatch`. Generator resource paths resolve from the generator file. You can use `~/` for your home directory. Shell variables such as `$HOME` do not expand inside YAML.

</details>

<a id="airss"></a>

### AIRSS

[简体中文](cli-parameters.zh-CN.md#airss) · [Contents](#contents)

Search for Si structures using a [seed file](../examples/01-prepare-inputs/si.cell), `ap` and `buildcell`.

```bash
matcsg run --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell \
  --num-structures 1 --workers 1 --dry-run
```

<a id="airss-parameters"></a>

#### Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `#NFORM` | int / range | `1-4` | Formula units per cell. Use a positive integer or an interval. |
| `#SYMMOPS` | int / range | `1-4` | Number of symmetry operations, 1–48. In Workbench, choose this or `#SYMMNO`. |
| `#VARVOL` | float | Omitted | Positive reference volume (Å³). Overrides automatic volume estimation. |
| `#MINSEP` | value or range | Omitted | Positive minimum distance or range (Å). Set a general value before overrides, e.g. `#MINSEP=1.5 Na-Cl=2.4`. |
| `#SLACK` | float | `0.25` | Fixed fractional reduction in minimum separation, [0, 1). Write 25% as `0.25`. |
| `#COMPACT` | flag | On | Reduce the cell basis. Write this directive without a value. |

<a id="airss-more"></a>

<details>
<summary>Cell and symmetry controls</summary>

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `#SYMMNO` | list | Omitted | Space-group numbers, 1–230. Accepts ranges, e.g. `#SYMMNO=62,139,221-230`. |
| `#SYSTEM` | choice | Omitted | Crystal system. Use `Tric`, `Mono`, `Orth`, `Tetra`, `Rhom`, `Hexa` or `Cubi`. |
| `#PACKING` | float | Omitted | Packing fraction in (0, 1]. Increasing it reduces the estimated volume. |
| `#AUTOSLACK` | float | Omitted | Initial fraction for gradual relaxation, [0, 1). Omit `#SLACK` when using this directive. |
| `#CONS` | float | Omitted | Limit differences in cell edge lengths, [0, 1]. |
| `#ACONS` | float | Omitted | Limit flattening of the cell, [0, 1). |
| `#BREAKAMP` | float | Omitted | Nonnegative amplitude of a random displacement that breaks symmetry (Å). |

</details>

AIRSS requires `ap` and `buildcell`. `--seed-cell` overrides the YAML key `seed_cell`. Place each directive on its own line in the [seed template](../examples/01-prepare-inputs/si.cell). Core writes `#FORMULA` from the input.

The defaults below describe the [bundled seed](../src/matcsg/config/ref_seed.cell). “Omitted” means that the template leaves the value to the generator. The Si example uses `NFORM=1`, `SYMMOPS=1`, `VARVOL=20` and `MINSEP=1.5`.

> When AIRSS generates and relaxes in one invocation, it uses the relaxation resources. Omit a separate generator `runtime` block.

[← Common generation parameters](#run)

<a id="pyxtal"></a>

### PyXtal

[简体中文](cli-parameters.zh-CN.md#pyxtal) · [Contents](#contents)

Build an inorganic crystal from a space group and Wyckoff sites. Preview the [rock salt NaCl example](../examples/generators/pyxtal-rocksalt.yaml).

```bash
matcsg run --generator pyxtal --formula NaCl \
  --generator-config examples/generators/pyxtal-rocksalt.yaml --dry-run
```

<a id="pyxtal-parameters"></a>

#### Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `space_group` | int | Required | Space group 1–230. PyXtal checks the exact initial space group. A higher detected symmetry is rejected too. |
| `seed` | int | Required | Random seed from 0 through 4294967295. The example uses `2718`. |
| `formula_units` | int | `1` | Positive formula-unit count. For NaCl, 4 means four Na and four Cl atoms. |
| `max_count` | int | `10` | Maximum construction attempts for each candidate. Must be positive. |
| `factor` | float | `1.1` | Positive initial volume scale for random cells. Omit it when using `lattice`. |

<a id="pyxtal-more"></a>

<details>
<summary>Hall settings, lattice, sites and distances</summary>

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `conventional` | bool | `true` | Use conventional-cell counts. With `false` the input counts refer to the primitive cell and Core converts them. |
| `hall_number` | int | Automatic | Hall setting 1–530. It must match `space_group`. One example is Hall 523 for space group 225. |
| `use_asu` | bool | `false` | Sample inside the asymmetric unit. |
| `t_factor` | float | `1.0` | Positive scale for default pair-distance tolerances. |
| `symprec` | float | `0.01` | Positive distance tolerance for symmetry recognition (Å). |
| `angle_tolerance` | float | `5` | Angular tolerance for symmetry recognition (°), (0, 180]. |
| `lattice` | dict | Automatic | Set three lengths (Å) and three angles (°). `a,b,c` must be positive and `alpha,beta,gamma` in (0, 180). The volume must be positive and the cell compatible with the Hall setting. |
| `sites` | dict | Automatic | Map each element to a list of `wyckoff` labels and optional fractional `coords` triples. Partial assignments must leave a feasible site count. |
| `element_pairs` | list | Built-in | Each item has `elements` and a positive `distance` (Å). Overrides apply only to that pair. Other pairs retain `t_factor`. |

</details>

<a id="pyxtal-config"></a>

<details>
<summary>YAML configuration</summary>

Pass the configuration with `--generator-config`. The [NaCl example](#example) uses the following compact form of [pyxtal-rocksalt.yaml](../examples/generators/pyxtal-rocksalt.yaml).

```yaml
space_group: 225
hall_number: 523
formula_units: 4
seed: 2718
lattice: {a: 5.64, b: 5.64, c: 5.64, alpha: 90, beta: 90, gamma: 90}
sites:
  Na: [{wyckoff: 4a, coords: [0, 0, 0]}]
  Cl: [{wyckoff: 4b}]
element_pairs:
  - {elements: [Na, Cl], distance: 2.4}
```

</details>

[← Common generation parameters](#run)

<a id="tcsp"></a>

### TCSP

[简体中文](cli-parameters.zh-CN.md#tcsp) · [Contents](#contents)

Substitute elements in known prototypes to generate SrTiO₃. First [prepare tcsp.yaml](#tcsp-files).

```bash
matcsg run --generator tcsp --formula SrTiO3 \
  --generator-config tcsp.yaml --topn 1 --num-structures 1 --dry-run
```

<a id="tcsp-parameters"></a>

#### Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--topn` | int | `10` | Number of prototype formulas to screen. Must be positive. |
| `--num-structures` | int | All | Maximum number of candidates to keep after substitution. |
| `database` | file | `data/data.csv` | Prototype index. |
| `target_space_group` | int | No limit | Filter the generated structures by space group, 1–230. |

<a id="tcsp-files"></a>

<details>
<summary>Resource paths, oxidation states and metadata</summary>

Copy the [resource template](../examples/01-prepare-inputs/tcsp.yaml) to `tcsp.yaml`. Set `resource_root` to your TCSP installation before running this preview. Other relative resource paths start at that root.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `resource_root` | directory | Required | Required in custom YAML. The packaged profile uses `~/packages/TCSP`. Relative paths resolve from the YAML file. |
| `template_dir` | directory | `data/mixed_data4` | Prototype CIF files. |
| `embeddings` | file | `data/matscholar-embedding.json` | Element embeddings. |
| `model_dir` | directory | `BERTOS/trained_models/ICSD_CN` | BERTOS oxidation-state model. |
| `tokenizer_dir` | directory | `BERTOS/tokenizer` | Tokenizer and vocabulary. |
| `allow_oxidation_fallback` | bool | `true` | Allow a less restrictive search if oxidation states do not match. |
| `save_metadata` | bool | `false` | Keep the prototype identity and substitution details. |

</details>

> `--topn` controls prototype retrieval. `--num-structures` caps retained candidates. `select --top-n` ranks relaxed results. In a task file, put `topn` in `generator_options`, never in the resource YAML.

[← Common generation parameters](#run)

<a id="mattergen"></a>

### MatterGen

[简体中文](cli-parameters.zh-CN.md#mattergen) · [Contents](#contents)

Use diffusion to generate crystals. Preview [target band gaps of 1, 2 and 3 eV](../examples/generators/mattergen/band-gaps.yaml).

```bash
matcsg run --task-config examples/generators/mattergen/band-gaps.yaml --dry-run
```

<a id="mattergen-parameters"></a>

#### Sampling parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `seed` | int | `2718` | Random seed from 0 through 4294967295. |
| `sampling_batch_size` | int | `2` | Positive generation batch size. A request for 3 samples runs as 2 + 1 with the default batch size. |
| `diffusion_guidance_factor` | float | `2.0` | Positive guidance strength for conditional models. Omit for unconditional generation. |
| `record_trajectories` | bool | `false` | Save native sampling frames in `RUN/TASK_ID/generation-trajectories/*.extxyz`. This consumes additional memory and disk space. |

<a id="mattergen-more"></a>

<details>
<summary>More sampling parameters</summary>

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `n_steps_corrector` | int | `1` | Corrections per diffusion step. Set to 0 to disable the corrector and the four settings below. |
| `position_snr` | float | `0.4` | Positive signal-to-noise ratio for position correction. |
| `cell_snr` | float | `0.2` | Positive signal-to-noise ratio for cell correction. |
| `position_max_step_size` | float | `1000000` | Positive step limit for the position corrector, in native sampler units. |
| `cell_max_step_size` | float | `1000000` | Positive step limit for the cell corrector, in native sampler units. |

> A partial final batch uses `(seed + 1) mod 2³²`. This also applies when the entire request is smaller than one batch. Keep the count, batch size and seed together when recording a run.

</details>

<a id="models"></a>

#### Models and targets

| Model | Target | Unit | Example |
| --- | --- | --- | --- |
| [`mattergen_base`](../examples/generators/mattergen/mattergen_base-tasks.yaml) | Unconditional generation | — | [Task](../examples/generators/mattergen/mattergen_base-tasks.yaml) · [Config](../examples/generators/mattergen/mattergen_base.yaml) |
| [`mp_20_base`](../examples/generators/mattergen/mp_20_base-tasks.yaml) | Unconditional MP-20 | — | [Task](../examples/generators/mattergen/mp_20_base-tasks.yaml) · [Config](../examples/generators/mattergen/mp_20_base.yaml) |
| [`chemical_system`](../examples/generators/mattergen/chemical_system-tasks.yaml) | Exact element set, variable ratios | — | [Task](../examples/generators/mattergen/chemical_system-tasks.yaml) · [Config](../examples/generators/mattergen/chemical_system.yaml) |
| [`space_group`](../examples/generators/mattergen/space_group-tasks.yaml) | Target symmetry | — | [Task](../examples/generators/mattergen/space_group-tasks.yaml) · [Config](../examples/generators/mattergen/space_group.yaml) |
| [`dft_band_gap`](../examples/generators/mattergen/dft_band_gap-tasks.yaml) | Band gap | eV | [Task](../examples/generators/mattergen/dft_band_gap-tasks.yaml) · [Config](../examples/generators/mattergen/dft_band_gap.yaml) |
| [`dft_mag_density`](../examples/generators/mattergen/dft_mag_density-tasks.yaml) | Magnetic moment density | μB/Å³ | [Task](../examples/generators/mattergen/dft_mag_density-tasks.yaml) · [Config](../examples/generators/mattergen/dft_mag_density.yaml) |
| [`ml_bulk_modulus`](../examples/generators/mattergen/ml_bulk_modulus-tasks.yaml) | Bulk modulus | GPa | [Task](../examples/generators/mattergen/ml_bulk_modulus-tasks.yaml) · [Config](../examples/generators/mattergen/ml_bulk_modulus.yaml) |
| [`chemical_system_energy_above_hull`](../examples/generators/mattergen/chemical_system_energy_above_hull-tasks.yaml) | Elements and energy above hull | eV/atom | [Task](../examples/generators/mattergen/chemical_system_energy_above_hull-tasks.yaml) · [Config](../examples/generators/mattergen/chemical_system_energy_above_hull.yaml) |
| [`dft_mag_density_hhi_score`](../examples/generators/mattergen/dft_mag_density_hhi_score-tasks.yaml) | Magnetic moment density and HHI | μB/Å³, index | [Task](../examples/generators/mattergen/dft_mag_density_hhi_score-tasks.yaml) · [Config](../examples/generators/mattergen/dft_mag_density_hhi_score.yaml) |

Targets guide generation. Verify actual properties independently.

<a id="runtime"></a>

<details>
<summary>Model paths and environment</summary>

These generator YAML fields apply to MatterGen and CrystalFlow. Check the [environment setup](maintenance/model-environments.md) before running. In YAML, indent `python` and `device` under `runtime`. The paths below illustrate the MatterGen band-gap setup. Replace them with the paths on your compute host.

```yaml
source_root: ~/packages/mattergen
model_dir: ~/packages/mattergen/checkpoints/dft_band_gap
environment_file: ~/matcsg-envs/mattergen/inventory.json
runtime:
  python: ~/matcsg-envs/mattergen/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `source_root` | directory | Required | Source checkout at the supported revision. |
| `model_dir` | directory | Required | Directory of one model. For CrystalFlow, e.g. `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20`. |
| `environment_file` | file | Required | JSON inventory with a `versions` mapping for the generator environment. |
| `runtime.python` | executable | Required | Executable in the matching external Python environment, with its adapter installed. |
| `runtime.device` | choice | Required | Set `cuda` for the two external generators. AIRSS, PyXtal and TCSP use `cpu` by default. |
| `runtime.omp_threads` | int | Inherited | Positive OpenMP thread count for generation. Inherits the run setting. |
| `runtime.mkl_threads` | int | Inherited | Positive MKL thread count for generation. Inherits the run setting. |
| `runtime.timeout` | float | Batch limit | Positive timeout for a generation call (s). The example uses 1800 seconds. The enclosing task budget still applies. |
| `runtime.cuda_visible_devices` | str | No override | CUDA only. One device ID as a string. Keep within the scheduler allocation. |
| `runtime.env` | dict | `{}` | Additional string environment variables. Managed thread, Python and GPU variables cannot be overridden here. |

</details>

<a id="mattergen-conditions"></a>

<details>
<summary>YAML conditions and ranges</summary>

Unconditional models sample the composition and structure. Conditional models use the specified inputs to guide the search. Select a model name to inspect its task YAML. Enter numbers without unit suffixes.

See the [task file format](#tasks). Specify `generation_mode` and `conditions` together.

| Model | `generation_mode` | `conditions` example |
| --- | --- | --- |
| `mattergen_base` | `unconditional` | `{}` |
| `mp_20_base` | `unconditional` | `{}` |
| `chemical_system` | `chemical_system` | `{elements: [Li, O]}` |
| `space_group` | `property` | `{space_group: 225}` |
| `dft_band_gap` | `property` | `{dft_band_gap: 2.0}` |
| `dft_mag_density` | `property` | `{dft_mag_density: 0.15}` |
| `ml_bulk_modulus` | `property` | `{ml_bulk_modulus: 200.0}` |
| `chemical_system_energy_above_hull` | `property` | `{elements: [Li, O], energy_above_hull: 0.05}` |
| `dft_mag_density_hhi_score` | `property` | `{dft_mag_density: 0.15, hhi_score: 1000.0}` |

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `elements` | list | Required | A nonempty list of distinct, supported elements. Every specified element must occur. |
| `space_group` | int | Required | MatterGen guidance, 1–230. Check the resulting symmetry independently. |
| `dft_band_gap` | float | Required | Nonnegative target band gap (eV). |
| `dft_mag_density` | float | Required | Nonnegative magnetic moment per unit volume (μB/Å³). |
| `ml_bulk_modulus` | float | Required | Positive bulk modulus (GPa). |
| `energy_above_hull` | float | Required | Nonnegative energy above the convex hull (eV/atom). Requires `elements` in the same row. |
| `hhi_score` | float | Required | Nonnegative supply concentration index. Pair with `dft_mag_density`. |

> “Required” applies only to the model rows that list a field. A target guides generation. Verify actual properties such as band gap and formation energy with a separate calculation.

For pressure and formation energy, see [CrystalFlow](#crystalflow-models).

</details>

<a id="mattergen-slurm"></a>

<details>
<summary>Slurm preview</summary>

The pinned model fixes the diffusion process at 1000 steps. The number of batches follows the requested sample count. The [three-target example](../examples/generators/mattergen/band-gaps.yaml) requests 1, 2 and 3 eV.

```bash
matcsg run --task-config examples/generators/mattergen/band-gaps.yaml \
  --num-structures 1 --executor slurm --workers 1 \
  --cpus-per-task 2 --mem 16G --gres gpu:1 --time 00:30:00 \
  --run-dir runs/gaps --output-dir outputs/gaps --dry-run
```

</details>

[← Common generation parameters](#run)

<a id="crystalflow"></a>

### CrystalFlow

[简体中文](cli-parameters.zh-CN.md#crystalflow) · [Contents](#contents)

Generate crystals by integrating a flow model. Preview [Si₃O₆ at 10 GPa](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml).

```bash
matcsg run --task-config examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml --dry-run
```

<a id="crystalflow-parameters"></a>

#### Sampling parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `seed` | int | `2718` | Random seed from 0 through 4294967295. |
| `sampling_batch_size` | int | `2` | Positive generation batch size. A request for 3 samples runs as 2 + 1 with the default batch size. |
| `ode_steps` | int | `100` | Positive integration step count. Omit when providing `step_lr`. |
| `step_lr` | float | Omitted | Step length in (0, 1]. The effective count is `round(1 / step_lr)`, with ties rounded to even. Do not combine with `ode_steps`. |
| `guide_factor` | float | `1.0` | Positive guidance strength. Only pressure and formation-energy models accept it. |
| `record_trajectories` | bool | `false` | Save native sampling frames in `RUN/TASK_ID/generation-trajectories/*.extxyz`. This consumes additional memory and disk space. |

<a id="crystalflow-more"></a>

<details>
<summary>Annealing and atom counts</summary>

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `anneal_coords` | bool | CSP `true`, DNG `false` | Anneal the coordinate updates. |
| `anneal_lattice` | bool | `false` | Anneal the lattice updates. |
| `anneal_type` | bool | `false` | DNG only. Cannot be enabled if a supplied `guide_factor` differs from 1 by less than 0.0001. |
| `anneal_slope` | float | CSP `5`, DNG `0` | Nonnegative slope. Choose a positive value for annealing to change the update strength. |
| `anneal_offset` | float | `0` | Start of annealing on the normalized interval [0, 1]. |
| `dataset` | choice | `mp_20` | DNG atom-count distribution. Other choices are `alex_20`, `alex_mp_20` and `perov_5`. |

</details>

<a id="crystalflow-models"></a>

#### Models and targets

| Model | Target | Unit | Example |
| --- | --- | --- | --- |
| [`CSP-mp-20`](../examples/generators/crystalflow/CSP-mp-20-tasks.yaml) | Fixed cell contents | — | [Task](../examples/generators/crystalflow/CSP-mp-20-tasks.yaml) · [Config](../examples/generators/crystalflow/CSP-mp-20.yaml) |
| [`DNG-mp-20`](../examples/generators/crystalflow/DNG-mp-20-tasks.yaml) | Unconditional generation | — | [Task](../examples/generators/crystalflow/DNG-mp-20-tasks.yaml) · [Config](../examples/generators/crystalflow/DNG-mp-20.yaml) |
| [`CSP-mp-calypso-60`](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml) | Cell composition and pressure | GPa | [Task](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml) · [Config](../examples/generators/crystalflow/CSP-mp-calypso-60.yaml) |
| [`DNG-mp-20-Ef`](../examples/generators/crystalflow/DNG-mp-20-Ef-tasks.yaml) | Formation energy | eV/atom | [Task](../examples/generators/crystalflow/DNG-mp-20-Ef-tasks.yaml) · [Config](../examples/generators/crystalflow/DNG-mp-20-Ef.yaml) |

> Set generation pressure in `conditions.pressure`. To relax at the same pressure, also select a backend and pass `--pressure 10` for this example. Core does not copy one value to the other.

<a id="crystalflow-runtime"></a>

<details>
<summary>Model paths and environment</summary>

Set `model_dir` to one CrystalFlow checkpoint, e.g. `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-calypso-60`. Check the [environment setup](maintenance/model-environments.md) and replace the paths below.

```yaml
source_root: ~/packages/crystalflow
model_dir: ~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-calypso-60
environment_file: ~/matcsg-envs/crystalflow/inventory.json
runtime:
  python: ~/matcsg-envs/crystalflow/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `source_root` | directory | Required | Source checkout at the supported revision. |
| `model_dir` | directory | Required | Directory of one model, e.g. `~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20`. |
| `environment_file` | file | Required | JSON inventory with a `versions` mapping for the generator environment. |
| `runtime.python` | executable | Required | Executable in the matching external Python environment, with its adapter installed. |
| `runtime.device` | choice | Required | Set `cuda` for the two external generators. AIRSS, PyXtal and TCSP use `cpu` by default. |
| `runtime.omp_threads` | int | Inherited | Positive OpenMP thread count for generation. Inherits the run setting. |
| `runtime.mkl_threads` | int | Inherited | Positive MKL thread count for generation. Inherits the run setting. |
| `runtime.timeout` | float | Batch limit | Positive timeout for a generation call (s). The example uses 1800 seconds. The enclosing task budget still applies. |
| `runtime.cuda_visible_devices` | str | No override | CUDA only. One device ID as a string. Keep within the scheduler allocation. |
| `runtime.env` | dict | `{}` | Additional string environment variables. Managed thread, Python and GPU variables cannot be overridden here. |

</details>

<a id="crystalflow-conditions"></a>

<details>
<summary>YAML conditions and ranges</summary>

Unconditional models sample the composition and structure. Conditional models use the specified inputs to guide the search. Select a model name to inspect its task YAML. Enter numbers without unit suffixes.

See the [task file format](#tasks). Specify `generation_mode` and `conditions` together.

| Model | `generation_mode` | `conditions` example |
| --- | --- | --- |
| `CSP-mp-20` | `formula` | `{formula: Na4Cl4}` |
| `DNG-mp-20` | `unconditional` | `{}` |
| `CSP-mp-calypso-60` | `property` | `{formula: Si3O6, pressure: 10.0}` |
| `DNG-mp-20-Ef` | `property` | `{formation_energy_per_atom: -2.0}` |

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `formula` | formula | Required | For CrystalFlow CSP, keep the complete cell contents. `Si3O6` has 9 atoms, `SiO2` only 3. |
| `pressure` | float | Required | Signed generation pressure (GPa). `--pressure` sets a separate external pressure during relaxation. |
| `formation_energy_per_atom` | float | Required | Signed formation energy per atom (eV/atom). Keep the sign of the target. |

> “Required” applies only to the model rows that list a field. A target guides generation. Verify actual properties such as band gap and formation energy with a separate calculation.

For band gap, magnetic moment density and bulk modulus, see [MatterGen](#models).

</details>

<a id="crystalflow-slurm"></a>

<details>
<summary>Slurm preview</summary>

Crystal structure prediction (CSP) fixes the cell composition. De novo generation (DNG) also predicts atom types. The [pressure example](../examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml) fixes three Si and six O atoms at a generation pressure of 10 GPa.

```bash
matcsg run --task-config examples/generators/crystalflow/CSP-mp-calypso-60-tasks.yaml \
  --num-structures 1 --executor slurm --workers 1 \
  --cpus-per-task 2 --mem 16G --gres gpu:1 --time 00:30:00 \
  --run-dir runs/press --output-dir outputs/press --dry-run
```

</details>

[← Common generation parameters](#run)

<a id="execution"></a>

## Relaxation & Run

[简体中文](cli-parameters.zh-CN.md#execution) · [Contents](#contents)

<a id="relax"></a>

### Relax structures

Set `--backend` for relaxation. This preview replays one stored Si candidate. Set `LIB` to the directory containing `Si/generation/*.cell` and `MACE` to a readable checkpoint file.

```bash
LIB="$HOME/MATCSGProjects/outputs/si"
MACE="$HOME/models/MACE.model"
matcsg run --formula Si --input-candidates "$LIB" \
  --backend symmetrix --model "$MACE" --device cpu \
  --optimizer FIRE --fmax 0.1 --max-iterations 200 --pressure 0.001 \
  --num-structures 1 --workers 1 --dry-run
```

To generate and relax in one run, replace `--input-candidates "$LIB"` with `--seed-cell examples/01-prepare-inputs/si.cell`. The replay path keeps the original candidates fixed.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--backend` | choice | None | `symmetrix` supports `cpu` and `cuda`. `ase` uses `cpu` only. `torch_sim` also supports indexed devices such as `cuda:0`. |
| `--model` | file | Preset | Local relaxation checkpoint. The preset expects `data/model/2023-12-03-mace-128-L1_epoch-199.model` in the source tree. Specify the actual file on your host. Conflicts with `--calculator`. |
| `--calculator` | str | By backend | Full AP calculator string matching the backend, e.g. `ase:symmetrix:/path/to/MACE.model`. |
| `--device` | choice | `cpu` | Relaxation device only. For generation use `runtime.device`. |
| `--optimizer` | choice | `FIRE` | Choose `FIRE` or `BFGS`. |
| `--fmax` | float | `0.1` | Positive force convergence threshold (eV/Å). |
| `--max-iterations` | int | `200` | Maximum optimizer steps, positive integer. |
| `--pressure` | float | `0.001` | External pressure during relaxation (GPa). Accepts finite values, including zero. |
| `--batch-size` | int | `1` | Positive batch limit for `torch_sim` relaxation of prepared candidates. Each call uses at most the number of inputs in its chunk. Direct AIRSS search does not pass a batch size to AP. |
| `--keep-trajectories` | flag | Off | Retain relaxation trajectories. Use `record_trajectories` for the separate generation trajectory. |
| `--ap-executable` | executable | `ap` | AP executable name or path. Required for AIRSS and for any relaxation. |

> In the tested AIRSSpy 0.1.4 build, `--pressure 0` fixes the cell with Symmetrix and ASE/MACE. The default of 0.001 GPa (1 MPa) permits cell changes. See [zero-pressure behavior](installation.md#airsspy-and-zero-pressure-relaxation).

<a id="resources"></a>

### Workers, threads and timeouts

Set these when you create a run. A manual `resume` can change `--workers` and execution options. The record keeps the scientific settings, thread counts and candidate limits.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--workers` | int | `1` | Concurrent worker processes in one run. Positive integer. For Slurm this limits concurrent array elements. |
| `--chunk-size` | int | `1` | Attempts per AP invocation. Positive integer. Separate from the generation and relaxation batch sizes. |
| `--omp-threads` | int | `1` | OpenMP threads per worker, positive integer. Conflicts with `--auto-threads`. |
| `--mkl-threads` | int | `1` | MKL threads per worker, positive integer. |
| `--auto-threads` | flag | Off | Choose OpenMP threads from available CPUs. Slurm requires `--cpus-per-task`. Local CUDA relaxation does not support this option. |
| `--candidate-timeout` | float | `600` | Positive per-candidate timeout (s). The AP limit is this value multiplied by the actual batch size. Generation can override it with `runtime.timeout`. |
| `--max_running_time` | float | No limit | Positive total time budget per system or task (s). Keep the underscores in this option. |

#### Which count controls what?

| Example | Effect |
| --- | --- |
| `--num-structures 6` | Request six samples per task for a deep generator. |
| `sampling_batch_size: 2` | Generate those six in three batches of two. |
| `--workers 2` | Allow two workers across tasks, subject to resources. |
| `--batch-size 2` | For replay with `torch_sim`, set `--chunk-size 2` as well to relax up to two structures together. |

<a id="slurm"></a>

### Local and Slurm execution

These options apply to `run` and `resume`. For example, after the [CrystalFlow preview](#crystalflow-slurm), check the saved request again with the following command. Add your cluster’s partition, account and activation script as needed.

```bash
matcsg resume runs/press --executor slurm --workers 1 \
  --cpus-per-task 2 --mem 16G --gres gpu:1 --time 00:30:00 --dry-run
```

> Keep `--dry-run` to inspect the planned `sbatch` command. Removing it from `resume` submits the job and can consume your allocation. Reuse the original control directory.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--executor` | choice | `local` | Choose `local` or `slurm`. Repeat `--executor slurm` on a Slurm resume. Scheduler resource options require Slurm. |
| `--dry-run` | flag | Off | Manual `run` saves the control directory. Continue with `resume`. [Automatic mode](#auto) only prints a plan. Repeat `run` without `--dry-run` to start. A preview of `resume` uses an existing run. No preview starts workers or calibration. |
| `--partition` | str | Site default | Slurm partition name. |
| `--account` | str | Site default | Account to charge. |
| `--cpus-per-task` | int | Thread count | Positive logical CPU count per task. Must cover the largest generation or relaxation thread requirement. |
| `--mem` | Slurm size | Site default | Memory request, e.g. `16G`. A number without a suffix is in MiB. |
| `--time` | Slurm time | Site default | Job wall time, e.g. `00:30:00`. Separate from `--max_running_time`. |
| `--gres` | str | None | CUDA jobs require an explicit request, e.g. `gpu:1` or `gpu:TYPE:1`. |
| `--exclude` | str | None | Nodes to exclude from the allocation. |
| `--activate-script` | file | None | Environment activation script accessible to compute nodes. |
| `--array-batch-size` | int | `1001` | Maximum elements per submitted array. Must be positive. |
| `--max-retries` | int | `2` | Nonnegative number of additional submissions allowed for each array index. Checked on resubmission. |
| `--sbatch` | command | `sbatch` | Submission executable name or path. |
| `--squeue` | command | `squeue` | Queue query command. Also accepted by `status`. |
| `--sacct` | command | `sacct` | Accounting query command. Also accepted by `status`. |
| `--no-progress` | flag | Off | Disable progress rendering. Also works with `status --watch`. |

<a id="resume"></a>

### Inspect and resume a run

Use the directory that contains `run.json` as `RUN`. The following commands inspect the [NaCl example](#example) in the same shell.

```bash
matcsg status "$DEMO/run" --json
realpath "$DEMO/run"
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `RUN` | directory | Required | Positional argument for `matcsg status RUN` and `matcsg resume RUN`. Supply the path to the directory containing `run.json`. |
| `--json` | flag | Off | For `status`. Print counters and candidate states in JSON. Conflicts with `--watch`. |
| `--watch` | flag | Off | For `status`. Observe progress continuously. Ctrl+C exits the observer and leaves the calculation running. |

`DONE` means the task reached a stopping condition. Check `GENERATED` for initial structures and `CONVERGED` or `NONCONVERGED` for relaxation. A finite pool may end with `inputs_exhausted`. For failures, inspect `generation.log` or `ap.log`.

After confirming there is no active job, use `matcsg resume RUN --workers 1` for a manual local run. An automatic run keeps its saved worker plan. For Slurm, repeat the [scheduler options](#slurm). Changing scientific parameters requires a new run.

<a id="auto"></a>

<details>
<summary>Automatic planning and calibration</summary>

Use automatic planning for AIRSS with Symmetrix or for frozen candidate replay with Symmetrix. Provide one or more `--formula` values or a single `--csv`. Supply a valid MACE file before previewing.

```bash
MACE="$HOME/models/MACE.model"
matcsg run --formula Si --seed-cell examples/01-prepare-inputs/si.cell \
  --num-structures 4 --backend symmetrix --model "$MACE" --device cpu \
  --auto-optimize --cpu-budget 2 --dry-run
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--auto-optimize` | flag | Off | Plan workers and batches. With `--dry-run` there is no saved run. Start with `run` after removing that flag. |
| `--cpu-budget` | int | Required | Total logical CPUs across all workers in automatic mode, 1–65536. |
| `--gpu-budget` | int | `0` | Use 0 for CPU or 1 for a single CUDA worker. The GPU budget must not exceed the CPU budget. Automatic CUDA under Slurm also needs `--gres gpu:TYPE:1`. Multi-GPU Slurm runs are experimental. |
| `--calibrate` | flag | Off | Run a real trial before the search. Conflicts with `--calibration-id`. |
| `--calibration-time` | int | `600` | Only with `--calibrate`. Trial duration from 1 to 86400 s, excluding queue time. |
| `--calibration-id` | str | None | Reuse a compatible completed trial in this workspace. |

> `--auto-optimize` sets its own concurrency and thread counts. Omit `--workers`, `--chunk-size`, `--omp-threads`, `--mkl-threads`, `--auto-threads` and `--cpus-per-task`.

<a id="calibration"></a>

#### Inspect a calibration trial

```text
matcsg calibration {status,results,cancel} ID [--workspace ROOT]
```

Use `status` for progress and `results` for the report. `cancel` stops the selected trial. See [automatic computing](automatic-computing.md).

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `ID` | str | Required | Positional argument. Use the 32-character trial ID printed by `matcsg run --calibrate`. |
| `--workspace` | directory | Current directory | The workspace that contains the `.matcsg` directory used by this trial. |

</details>

<a id="analysis"></a>

## Analysis

[简体中文](cli-parameters.zh-CN.md#analysis) · [Contents](#contents)

<a id="select"></a>

### Rank structures · matcsg select

Select the lowest enthalpy per atom within a single composition. Compare structures calculated with the same model and external conditions. Replace `runs/relax` with a run containing at least one converged Si candidate.

```bash
matcsg select --run runs/relax --formula Si --top-n 1 --output si.csv --cp best
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--run` | directory | Required | Control directory for a run with relaxed structures. |
| `--formula` | formula | Choose one | Choose one system in a formula run. |
| `--task-id` | str | Choose one | Select an explicit task instead of a formula. |
| `--composition` | formula | Omitted | For `--task-id` only. Required if converged structures span more than one reduced composition. |
| `--top-n` | int | `1` | Exact count to return. Must be positive and no larger than the number of eligible results. |
| `--output` | file | Terminal | Write the ranking to a CSV file or print CSV to standard output. |
| `--cp` | directory | None | Copy the selected RES files into this directory. |

<a id="match"></a>

### Reference matching · matcsg match

Compare the initial NaCl structure from the [quick example](#example) with the local [reference table](../examples/01-prepare-inputs/references.csv). Use a separate output directory to keep the original reports.

```bash
mkdir -p "$DEMO/check"
matcsg match --run "$DEMO/run" --csv examples/01-prepare-inputs/references.csv \
  --stage generation --output "$DEMO/check/matches.csv" \
  --structures-output-dir "$DEMO/check/hits"
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--run` | directory | Required | Control directory containing committed results. |
| `--output` | file | Required | CSV with per-candidate results. Summary tables go alongside it. |
| `--csv` | file | By run | Required for a formula run. Columns are `formula,reference_cif`. Relative CIF paths start at the CSV folder. |
| `--task-id` | str | All | Optional filter for an explicit task run. Without applicable references, task results are labeled `no_reference`. |
| `--stage` | choice | `relax` | `generation` compares initial candidates. `relax` uses converged results. `both` reports stages separately. |
| `--top-n` | int or all | `all` | Only `relax` accepts a positive number for the lowest-enthalpy subset. Use `all` for `generation` or `both`. |
| `--ltol` | float | `0.2` | Positive relative lattice-length tolerance. |
| `--stol` | float | `0.3` | Positive normalized site-distance tolerance. The scale is the average free length per atom. |
| `--angle-tolerance` | float | `5` | Positive angular tolerance for structural matching (°). |
| `--success-output` | file | `success.csv` | Successful groups. Defaults to the main output folder. |
| `--fail-output` | file | `fail.csv` | Failed groups. Defaults to the main output folder. |
| `--structures-output-dir` | directory | None | Copy matched structures. Omit to write reports only. |

> A geometric match does not establish thermodynamic stability. Missing references and unreadable structures must be distinguished from geometric mismatches.

<a id="files"></a>

### Find files or open them in Workbench

Find initial structures under `OUTPUT/FORMULA/generation/` and relaxed results under `OUTPUT/FORMULA/relax/BACKEND/RUN_ID/`. Explicit tasks use `OUTPUT/tasks/TASK_ID/`. Workbench may add a composition subdirectory.

Use **Register a run** in Workbench and paste the absolute path printed by `realpath`. Both the control and output directories must be in the default workspace or a registered historical directory. Registration gives read-only access. Continue the calculation from the CLI.

<a id="data"></a>

<details>
<summary>Build a dataset · matcsg dataset build</summary>

Use a CSV with formulas and local reference paths for this example. It writes a normalized `dataset.csv` and a reference directory. Use a fresh output directory.

```bash
matcsg dataset build examples/01-prepare-inputs/references.csv \
  --output-dir reports/dataset
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `INPUT.csv` | file | Required | Positional input table. Local `reference_cif` paths are relative to this CSV. |
| `--output-dir` | directory | Required | Destination for the standardized dataset. |
| `--reference-dir` | directory | None | Additional source directory for local reference structures. |
| `--from-mp` | flag | Off | Look up unresolved references using Materials Project (MP). Configure `MP_API_KEY` on the host first. |
| `--timeout` | int | `180` | Positive MP request timeout (s). |
| `--overwrite` | flag | Off | Allow existing dataset output to be replaced. |

</details>

<a id="getref"></a>

<details>
<summary>Resolve missing references · matcsg getref</summary>

> If you omit `--output-csv`, `getref` writes to the input CSV. Specify a new name to preserve the original. The example uses a local CIF. Online MP lookups require `MP_API_KEY`.

```bash
matcsg getref --csv examples/01-prepare-inputs/references.csv \
  --output-dir refs --output-csv references-new.csv --missing-csv missing.csv
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--csv` | file | Required | Source table with the formulas or material IDs to resolve. |
| `--output-dir` | directory | CSV folder | Folder for downloaded reference structures. |
| `--output-csv` | file | Input file | Write the updated `reference_cif` column to this file. |
| `--missing-csv` | file | None | Optional report listing unresolved entries. |
| `--timeout` | int | `180` | Positive MP request timeout (s). |

</details>

<a id="benchmark"></a>

<details>
<summary>Sample a benchmark · matcsg benchmark</summary>

This preview uses the single record from [dataset build](#data). A one-row dataset puts its only structure in the highest percentile, L8. A single record cannot establish the material’s absolute search difficulty.

```bash
matcsg benchmark --source csv --input reports/dataset/dataset.csv \
  --dataset salt --levels L8 --per-level 1 --seed 2718 --dry-run
```

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `--source` | choice | Required | Use `csv` for a local file or `mp` for Materials Project. MP queries require `MP_API_KEY`. |
| `--input` | file | By source | Required for `--source csv`. Omit for `--source mp`. |
| `--dataset` | str | `crystal_bench_v1` | Stable name for the benchmark dataset. Independent of the CrystalFlow `dataset` field. |
| `--output-dir` | directory | `data/benchmark` | Root directory for benchmark output. |
| `--levels` | list | Automatic | Pass levels separated by spaces, e.g. `L1 L3`. Omitting this option produces balanced L1, L3, L5 and L8 files. |
| `--per-level` | int | `200` | Positive sample count per selected level when `--levels` is provided. |
| `--seed` | int | `20260727` | Random seed for sampling. |
| `--batch-size` | int | `250` | Positive MP request batch size. |
| `--symprec` | float | `0.01` | Distance tolerance for symmetry analysis (Å). |
| `--angle-tolerance` | float | `5` | Angular tolerance for symmetry analysis (°). |
| `--limit` | int | No limit | Read only the first N records. N must be positive. |
| `--timeout` | int | `180` | Positive MP request timeout (s). |
| `--overwrite` | flag | Off | Allow replacement of the manifest and changed CIF files. |
| `--dry-run` | flag | Off | Analyze the input and sample without writing output files. |

</details>

[CLI guide](usage.md) · [Generation controls](generation-controls.md) · [Workbench guide](workbench.md)

The parameter layout draws on [ASE optimization](https://docs.ase-lib.org/ase/optimize.html) and [LAMMPS command syntax](https://docs.lammps.org/minimize.html). Defaults refer to MATCSG.
