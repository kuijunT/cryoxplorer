# Crystal generation controls and batch targets

[简体中文](generation-controls.zh-CN.md) · [Workbench guide](workbench.md)

## Start with a band gap

In **New experiment**, open **Generation method** and choose **MatterGen · Property targets** under **Conditional generation**. Select **Band gap**. Workbench matches `dft_band_gap` within your [shared profile](workbench.md#share-one-profile-across-models). Choose a profile if several match. If none is available, save the draft and open the environment settings to prepare the weights or register existing files. Return to the draft and check the model, units and rows.

Add rows individually, paste `1.0`, `2.0` and `3.0` on separate lines, or import the [band gap CSV](../examples/generators/mattergen/band-gaps.csv). With 10 requests per row this asks for 30 candidates. **The target properties have not been evaluated.** A completed generation run yields candidate structures. Evaluate gaps, magnetism, moduli and energies separately. Space group guidance can also miss its target. Use PyXtal for an exact initial space group check.

- Use a UTF-8 CSV with headers matching the keys below and an optional `task_id`. Pasted rows can omit the header and IDs. Separate fields with commas or tabs. IDs must be unique and start with an ASCII letter or digit. Import up to 10,000 rows at once.
- Pair joint targets on the same row, as in the [elements and stability CSV](../examples/generators/mattergen/composition-stability.csv) and the [composition and pressure CSV](../examples/generators/crystalflow/pressures.csv). Quote element lists containing commas, e.g. `"Li,O"`. Leave units out of numeric cells.
- Each experiment shares a model and sampling parameters. Check the rows after switching targets. Submit separate experiments for different checkpoints. Templates, copies and drafts retain the conditions.

[Band gap batch form](images/workbench-band-gaps-en.png) · [Pressure and composition form](images/workbench-pressure-en.png) · [Rock salt lattice and sites form](images/workbench-rocksalt-en.png)

**Check the preview.** The band gap screenshot uses rows `gap-01` through `gap-03` for 1, 2 and 3 eV. The pressure screenshot uses `ambient` and `compressed` for the same full cell `Si3O6` at 0 and 10 GPa. At 10 samples per row, the two experiments request 30 and 20 samples respectively. CrystalFlow’s `conditions.pressure` guides generation. To relax at each matching pressure, split the runs and set the relaxation pressure separately.

### Run the same experiment from the CLI

Use the same release for the client, Linux core and adapters in both model environments. The installer provides online and offline commands. Prepare model weights separately.

Start at the source or extracted Workbench root. Edit `source_root`, `model_dir`, `environment_file` and `runtime.python` in the [model YAML](../examples/generators/mattergen/dft_band_gap.yaml) to match the computing host. In the workbench, select the [dedicated environment and project folder](generator-installation.md). The CLI field `model_dir` includes the checkpoint folder, e.g. `~/packages/mattergen/checkpoints/dft_band_gap`. The example Python environments are under `~/matcsg-envs`. The task file resolves `generator_config` relative to its own directory. Use new paths for each new run and run the deep models within a GPU allocation.

```bash
matcsg run --task-config examples/generators/mattergen/band-gaps.yaml \
  --num-structures 10 --workers 1 --omp-threads 2 --candidate-timeout 1200 \
  --run-dir runs/gaps --output-dir outputs/gaps
matcsg status runs/gaps --json
```

If interrupted, confirm the original task has stopped before running `matcsg resume runs/gaps` in the same GPU environment. The example model YAML sets `runtime.timeout: 1800`, giving the generation step a timeout of 1800 seconds.

The [task YAML](../examples/generators/mattergen/band-gaps.yaml) stores row-specific inputs under `tasks[].conditions`. The generator YAML contains the shared controls. `resume` reuses frozen candidates and checks recorded resource identities for the model, source, environment and adapter. Independent GPU runs with identical seeds can differ.

## Official models and targets

Unconditional sampling draws both composition and structure from the model. Conditional sampling supplies the indicated inputs during generation. A model accepts exactly the listed set of keys. A plus sign joins two fields on one row or in one `conditions` mapping.

| Official model | `generation_mode` | Example conditions and bounds |
|---|---|---|
| `mattergen_base` | `unconditional` | `{}` |
| `mp_20_base` | `unconditional` | `{}` |
| `chemical_system` | `chemical_system` | `elements: [Li, O]` |
| `space_group` | `property` | `space_group: 225` (1–230) |
| `dft_band_gap` | `property` | `dft_band_gap: 2.0` (≥ 0 eV) |
| `dft_mag_density` | `property` | `dft_mag_density: 0.15` (≥ 0 μB/Å³) |
| `ml_bulk_modulus` | `property` | `ml_bulk_modulus: 200` (> 0 GPa) |
| `chemical_system_energy_above_hull` | `property` | `elements: [Li, O]` + `energy_above_hull: 0.05` (≥ 0 eV/atom) |
| `dft_mag_density_hhi_score` | `property` | `dft_mag_density: 0.15` (≥ 0 μB/Å³) + `hhi_score: 1000` (≥ 0) |
| `CSP-mp-20` | `formula` | `formula: Na4Cl4` |
| `CSP-mp-calypso-60` | `property` | `formula: Si3O6` + `pressure: 10` (GPa) |
| `DNG-mp-20` | `unconditional` | `{}` |
| `DNG-mp-20-Ef` | `property` | `formation_energy_per_atom: -2` (eV/atom) |

MatterGen `elements` must be a nonempty list of distinct supported elements. Candidates must contain precisely that set, with variable ratios. `hhi_score` uses the model's native dimensionless supply concentration score. CrystalFlow `formula` specifies the complete unit cell. `Na4Cl4` means eight atoms. Pressure and formation energy accept signed finite numbers in the stated units. The model applies its own scaler for the selected property. Generation and relaxation pressure are separate settings. The form indicates differences. Input bounds alone make no claim about the model's training distribution.

### Commands for each checkpoint

Define `sample` once, then run the commands of interest. Each model has a `model-name.yaml` and a corresponding `model-name-tasks.yaml`. Adjust the resource paths first.

```bash
sample() {
  matcsg run --task-config "examples/generators/$1/$2-tasks.yaml" \
    --num-structures "$3" --workers 1 --omp-threads 2 --candidate-timeout 1200 \
    --run-dir "runs/$2" --output-dir "outputs/$2"
}
sample mattergen mattergen_base 1
sample mattergen mp_20_base 1
sample mattergen chemical_system 2
sample mattergen space_group 1
sample mattergen dft_band_gap 1
sample mattergen dft_mag_density 1
sample mattergen ml_bulk_modulus 1
sample mattergen chemical_system_energy_above_hull 2
sample mattergen dft_mag_density_hhi_score 1
sample crystalflow CSP-mp-20 2
sample crystalflow CSP-mp-calypso-60 2
sample crystalflow DNG-mp-20 1
sample crystalflow DNG-mp-20-Ef 2
```

## Sampling controls

Both generators use `seed` (default 2718, integer 0–4294967295), `sampling_batch_size` (default 2, positive integer) and `record_trajectories` (default `false`). Three samples with batch size two run as 2 + 1. Invalid samples are recorded and do not trigger automatic replacements.

### MatterGen

MatterGen uses `seed` for full batches. The adapter starts a separate sampler with `(seed + 1) mod 2³²` for a partial batch, including when the request is smaller than the batch size. Keep both the batch size and request count unchanged when reproducing a run.

| Parameter | Default | Effect and constraints |
|---|---:|---|
| `diffusion_guidance_factor` | 2 | Positive guidance strength for conditioned models only |
| `n_steps_corrector` | 1 | Nonnegative integer corrector count per diffusion step. Zero disables correction |
| `position_snr`, `cell_snr` | 0.4, 0.2 | Positive position and lattice corrector signal-to-noise ratios |
| `position_max_step_size`, `cell_max_step_size` | 1000000 each | Positive native step limits on the respective correctors |

The discrete diffusion schedule is fixed at 1000 steps. The requested count determines the number of batches. SNR and step limits apply only during correction. See the [pinned MatterGen source](https://github.com/microsoft/mattergen/tree/92423660a8bd70e83679086e88f88596d484dc16).

### CrystalFlow

| Parameter | Default | Effect and constraints |
|---|---:|---|
| `ode_steps` | 100 | Positive integer integration count |
| `step_lr` | Unset | In (0, 1]. Omit `ode_steps` when using this. The effective step count is `round(1 / step_lr)` with ties to even |
| `anneal_coords` | CSP on, DNG off | Coordinate annealing |
| `anneal_lattice` | Off | Lattice annealing |
| `anneal_type` | Off | Available only for DNG atom-type prediction. Disabled when `guide_factor` differs from 1 by less than 0.0001 because the native sampler bypasses that branch |
| `anneal_slope` | CSP 5, DNG 0 | Nonnegative slope. Use a nonzero slope to change annealing strength |
| `anneal_offset` | 0 | Annealing offset in [0, 1] |
| `guide_factor` | 1 | Positive guidance for pressure or formation energy |
| `dataset` | `mp_20` | DNG atom-count prior. Choose `mp_20`, `alex_20`, `alex_mp_20` or `perov_5` |

The prior only sets the distribution of sampled cell sizes. See the [pinned CrystalFlow source](https://github.com/ixsluo/CrystalFlow/tree/9c25ff0245d787efd87c9d1d797a8968443608cc) and [checkpoint archive](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1).

## PyXtal 1.1.5 for 3D inorganic crystals

With PyXtal available on CPU, try [fixed rocksalt](../examples/generators/pyxtal-rocksalt.yaml) or substitute the [random lattice example](../examples/generators/pyxtal.yaml).

```bash
matcsg run --generator pyxtal --generator-config examples/generators/pyxtal-rocksalt.yaml \
  --formula NaCl --num-structures 2 --workers 1 \
  --run-dir runs/rocksalt --output-dir outputs/rocksalt
```

| Parameter | Default or example | Effect and constraints |
|---|---|---|
| `space_group`, `seed` | Form 225, 2718 | Required in YAML. Integer group 1–230. Seed range as above |
| `formula_units` | YAML 1, form 4 | Positive integer multiplier of the supplied counts |
| `conventional` | `true` | Count atoms in the selected cell. Set `false` for primitive input counts with centering conversion |
| `hall_number` | Optional, e.g. 523 | Integer 1–530 belonging to this space group. Determines axes, origin, multiplicities and fractional coordinate convention |
| `use_asu` | `false` | Sample inside the asymmetric unit |
| `max_count` | 10 | Positive integer limit on native construction attempts per candidate |
| `factor` | 1.1 | Positive random volume multiplier. Omit for a fixed lattice |
| `t_factor` | 1 | Positive scaling factor for default distance tolerances |
| `symprec`, `angle_tolerance` | 0.01 Å, 5° | Positive symmetry detection distance and angle tolerance in (0, 180°] |
| `lattice` | Optional | Positive `a,b,c` in Å and `alpha,beta,gamma` in (0, 180°). The volume must be positive and the metric compatible with the Hall setting |
| `sites` | Optional | List `wyckoff` labels and optional representative fractional `coords: [x, y, z]` by element. Partial assignments are allowed |
| `element_pairs` | Optional | Each entry specifies `elements: [Na, Cl]` and a positive `distance: 2.4` in Å. Other pairs retain the scaled defaults |

For example, `NaCl` times four provides four Na and four Cl atoms for `4a` and `4b`. Remaining counts must fit the available sites. Checks cover duplicate occupation, representative coordinates, periodic minimum distances, composition and **exact** initial space group. A higher detected symmetry also fails. `force_pass` stays off. See the [PyXtal API](https://pyxtal.readthedocs.io/en/latest/pyxtal.html#pyxtal.pyxtal.from_random).

## Generation trajectories and troubleshooting

Enabling `record_trajectories` increases memory and storage use. Download `<run>/<task_id>/generation-trajectories/sample-000001.extxyz` and subsequent one-based samples from the experiment's files tab. These files are separate from relaxation trajectories. Intermediate frames can be noisy. Use the final `.cell` for the generated structure.

For incompatible conditions, check the checkpoint directory, task mode and column names. For a digest mismatch, check the official weights, configuration, scalers and adapter version before changing anything referenced by a frozen run. If the accepted pool is short, inspect `generation.log` and the preparation records for individual outcomes.
