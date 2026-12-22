# Command-line guide

**English** · [简体中文](usage.zh-CN.md) · [CLI parameter reference](cli-parameters.md) · [Four hands-on lessons](README.md#command-line-lessons) · [Graphical workbench](workbench.md)

[Install Core and the required tools](installation.md) on Linux. Run examples from the source root with fresh output and control directories. Prepare any referenced models, resource YAMLs and reference CIFs before running the commands.

## Command reference

Replace `RUN` with the control directory containing `run.json`. You can also [register that directory in the workbench](workbench.md#run-and-recover-an-experiment) for read-only analysis.

| Goal | Command |
| --- | --- |
| Inspect launch options | `matcsg run --help` |
| Check progress | `matcsg status RUN --json` or `matcsg status RUN --watch` |
| Continue with one worker | `matcsg resume RUN --workers 1` |
| Match references or select candidates | `matcsg match --help` or `matcsg select --help` |
| Build a dataset or benchmark | `matcsg dataset build --help` or `matcsg benchmark --help` |

## 1. Generate structures for one formula

### AIRSS

Use the [included example seed](../examples/01-prepare-inputs/si.cell), then run:

```bash
matcsg run --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell \
  --generate-only --num-structures 5 \
  --output-dir outputs/airss-si --run-dir runs/airss-si
```

AIRSS is the default generator. It uses external `ap` and `buildcell`, even for pure generation.
The seed contains AIRSS generation constraints; MATCSG inserts the requested formula.
`--num-structures 5` means up to five attempts for this formula, including generation failures.
It does not request five converged or reference-matching structures.

### TCSP

Use the [custom resource configuration](installation.md#3-tcsp-generator):

```bash
matcsg run --generator tcsp --generator-config configs/tcsp.yaml \
  --formula SrTiO3 --topn 10 --num-structures 5 --generate-only \
  --output-dir outputs/tcsp-srtio3 --run-dir runs/tcsp-srtio3
```

`--topn` is the number of template formulas selected by TCSP; it is not a candidate count.
Omit `--num-structures` to retain all native candidates, or set it to cap retention in the native order.
TCSP completes native generation before truncating the library, so a small retention limit does not necessarily
reduce template-search/inference preparation time.

A finite library can have fewer than the requested candidates. `inputs_exhausted` is a normal stopping reason,
not an instruction to generate replacement candidates. Unsupported chemistry or exhausted invalid templates may
instead cause a preparation failure; inspect `generation.log`.

### PyXtal

Install the optional extra described in [Installation](installation.md#pyxtal-generator-optional), then use the
[NaCl example](../examples/generators/pyxtal.yaml):

```bash
matcsg run --generator pyxtal --generator-config examples/generators/pyxtal.yaml \
  --formula NaCl --num-structures 3 --run-dir runs/pyxtal-nacl --output-dir outputs/pyxtal-nacl
matcsg status runs/pyxtal-nacl --json
```

This configuration requests space group 225, seed 2718 and four formula units: each accepted candidate contains
four Na and four Cl atoms. A supplied `Na4Cl4` with `formula_units: 1` means the same cell counts; using that formula
with `formula_units: 4` instead requests Na16Cl16. Original formula counts are retained even when the public formula
directory uses the reduced name. Formula-mode task YAML and CSV inputs use the same Adapter.

`space_group` (1–230) and `seed` (0–2^32−1) are required. `formula_units` defaults to 1 and `max_count` to 10;
both must be positive integers. No `topn` override is supported. `max_count` bounds each upstream construction call.
No `--num-structures` means one construction request; N means N calls, not a promise of N accepted structures.
Failed searches, wrong composition and symmetry rejections can leave a shorter pool. A nonempty pool uses the existing
`inputs_exhausted` rule; a completely rejected pool fails with its sample indices and reasons.

The Adapter checks the **exact** identified group at `symprec=0.01 Å` and angle tolerance `5°`, including rejecting a
higher group. These tolerances and the installed PyXtal version are saved in effective settings. Implementation and
symmetry/element-table hashes are checked on recovery. Fully frozen candidates are reused without resampling.

To relax a new run, provide a prepared local model and the existing backend options:

```bash
matcsg run --generator pyxtal --generator-config examples/generators/pyxtal.yaml \
  --formula NaCl --num-structures 1 --backend symmetrix --model "$MODEL_PATH" \
  --fmax 0.1 --max-iterations 200 --workers 1 --omp-threads 1 --mkl-threads 1 \
  --run-dir runs/pyxtal-nacl-relax --output-dir outputs/pyxtal-nacl-relax
```

Pure generation needs no AP; relaxation needs the same AP/backend/model installation as other Candidates generators.
Use fresh directories for each new run. `DONE` alone does not mean relaxed, converged or reference-matched.

### External model Generators

See [property ranges and batch examples](generation-controls.md). Keep joint targets on the same row and evaluate target properties independently after generation.

Prepare [separate environments for MatterGen and CrystalFlow](installation.md#mattergen-and-crystalflow).
Do not run model inference on a login node. All paths below are placeholders to replace with your local assets.
The [workbench form](generator-installation.md) uses the Python environment and the project directory to locate models and the inventory. CLI YAML includes the model ID in `model_dir` and specifies its source checkout, inventory and interpreter.

```yaml
# mattergen.yaml
model_dir: ~/packages/mattergen/checkpoints/mattergen_base
source_root: ~/packages/mattergen
environment_file: ~/matcsg-envs/mattergen/inventory.json
seed: 2718
sampling_batch_size: 2
runtime:
  python: ~/matcsg-envs/mattergen/bin/python
  device: cuda
  omp_threads: 2
  mkl_threads: 1
  timeout: 1800
```

```yaml
# mattergen-task.yaml
version: 1
generator: mattergen
generator_config: mattergen.yaml
tasks:
  - task_id: mg-base
    generation_mode: unconditional
    conditions: {}
```

```bash
# Run within your formal GPU allocation; N=3 exercises a two-sample batch plus a one-sample remainder.
matcsg run --task-config mattergen-task.yaml --num-structures 3 --workers 1 --omp-threads 2 \
  --run-dir runs/mg-base --output-dir outputs/mg-base
matcsg status runs/mg-base --json
```

MatterGen base supports empty unconditional conditions. For chemical-system generation, use a CLI YAML
pointing to `~/packages/mattergen/checkpoints/chemical_system`, add `diffusion_guidance_factor: 2.0`, and use
`generation_mode: chemical_system` with `conditions: {elements: [Li, O]}`. Core records an endpoint lacking either
requested element as INVALID; this condition does not fix Li/O ratios. Fixed-formula MatterGen is not supported.
Sampling uses the native 1000-step configuration, records trajectories only on request and gives a remainder call an independent
deterministic child seed. No invalid endpoints are replenished automatically.
The seed records sampling initialization, not a guarantee of identical independent GPU runs. The exercised
pure-generation and generation-plus-relaxation runs produced differing initial endpoints with the same seed/batch
size; the cause has not been isolated. Frozen resume was verified to reuse the original candidates without sampling.

For CrystalFlow, the resource YAML uses the same fields, with its own Python, source and inventory; set
`model_dir: ~/packages/crystalflow/ckpt-v1.0.0/CSP-mp-20` and add `ode_steps: 100`.
Exactly one checkpoint and all three scaler files are required. Then, within a GPU allocation:

```bash
matcsg run --generator crystalflow --generator-config crystalflow.yaml --formula Na4Cl4 \
  --num-structures 3 --workers 1 --omp-threads 2 --run-dir runs/cf-csp --output-dir outputs/cf-csp
```

Na4Cl4 is passed as eight atoms, never reduced to a two-atom model input. Formula task YAML uses the same constraint.
DNG uses a separate YAML selecting `DNG-mp-20`, a task file with `generator: crystalflow`,
`generation_mode: unconditional`, and empty conditions. Its native MP-20 atom-count prior is preserved.
Use `CSP-mp-calypso-60` for complete cell counts and generation pressure, or `DNG-mp-20-Ef` for formation energy. Both use `generation_mode: property` and their own native scalers.

Both Generators hand ordinary CELL files to the existing freeze/Records/AP path. Add the usual `--backend` and
local `--model` to relax, or replay frozen candidates without resampling. GPU requirements apply to generation
independently of relaxation's device. Local CUDA requires one worker. Slurm resource configuration remains the
existing executor configuration. Check [validation limits](maintenance/model-environments.md#validation-limits)
for actual native/CLI/AP results and any unverified cases.

## 2. Generate and relax

Select `--backend` explicitly and omit `--generate-only`. With `MODEL_PATH` pointing to a compatible local checkpoint:

```bash
matcsg run --generator airss --formula Si \
  --seed-cell examples/01-prepare-inputs/si.cell --num-structures 1 \
  --backend symmetrix --model "$MODEL_PATH" --device cpu \
  --optimizer FIRE --fmax 0.1 --max-iterations 200 \
  --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir outputs/si-relax --run-dir runs/si-relax
```

For a TCSP full workflow, keep its Generator configuration:

```bash
matcsg run --generator tcsp --generator-config configs/tcsp.yaml \
  --formula SrTiO3 --topn 1 --num-structures 1 \
  --backend symmetrix --model "$MODEL_PATH" --device cpu \
  --fmax 0.1 --max-iterations 200 --workers 1 \
  --output-dir outputs/srtio3-relax --run-dir runs/srtio3-relax
```

TCSP relaxation uses `ap` even though its pure generation path does not.
Defaults are FIRE, `fmax=0.1 eV/angstrom`, 200 optimizer steps, and `--pressure 0.001` in GPa.
`--model` and `--calculator` are mutually exclusive.

**Choosing the pressure.** With the [checked AIRSSpy 0.1.4 builds](installation.md#airsspy-and-zero-pressure-relaxation),
`--pressure 0` fixes the cell for Symmetrix and ASE/MACE. Only atomic positions relax.
The default allows cell length and angle changes at 1 MPa. Exact zero-pressure cell optimization
requires separate cell control. The torch_sim preset follows a different code path.

Other supported presets, after separately installing their runtimes:

```bash
matcsg run --formula Si --seed-cell examples/01-prepare-inputs/si.cell --num-structures 1 \
  --backend ase --model "$MODEL_PATH" \
  --output-dir outputs/si-ase --run-dir runs/si-ase

matcsg run --formula Si --seed-cell examples/01-prepare-inputs/si.cell --num-structures 1 \
  --backend torch_sim --model "$MODEL_PATH" --device cpu \
  --output-dir outputs/si-torchsim --run-dir runs/si-torchsim
```

Symmetrix supports `--device cpu` and `--device cuda`; it does not accept `cuda:0`.
The ASE preset uses CPU only. The `torch_sim` preset also accepts `cuda:N`.
For vectorized relaxation of prepared candidates with `torch_sim`, set both `--chunk-size 2` and
`--batch-size 2` to process up to two candidates together. The direct AIRSS search above does not
pass a batch size to AP. Generate first and replay the candidates for batched relaxation.
For local CUDA execution, use `--workers 1`. Slurm CUDA jobs require explicit `--gres` resources.
Neither selecting a CUDA backend nor displaying its name validates CUDA runtime/model compatibility.

## 3. CSV batches

Generation needs a CSV with a `formula` header:

```bash
matcsg run --csv examples/01-prepare-inputs/formulas.csv --generator airss \
  --seed-cell examples/01-prepare-inputs/si.cell --generate-only --num-structures 2 \
  --workers 2 --omp-threads 1 --mkl-threads 1 \
  --output-dir outputs/batch-generation --run-dir runs/batch-generation
```

Choose seed constraints suitable for the listed compositions; a silicon demonstration seed is not a universal
chemistry prescription. The command accepts repeated `--csv` paths or repeated `--formula` values, but these two
input modes cannot be mixed. Each CSV creates an independent run; formulas are normalized and deduplicated
within that CSV, never across CSVs. Repeated actual CSV paths (including aliases through symlinks) are rejected.
All CSVs and basic target paths are checked before creating any run. Count limits apply **per formula**,
not to the whole CSV.

Use the same CSV interface for TCSP by selecting `--generator tcsp --generator-config configs/tcsp.yaml`.
For full relaxation, omit `--generate-only` and add a prepared backend/model.

Local CSV runs execute in command-line order; `--workers` controls formula concurrency within the current run.
A completed run reporting failure does not prevent execution of the next CSV. Preparation errors or interruptions
stop the command; previously created runs/results are retained, without cross-run rollback.
Slurm submits each CSV independently: `--workers` applies per run, so total resource concurrency can add up.
OMP/MKL settings control each task's thread budget;
ensure the machine has enough permitted CPUs and memory. `--auto-threads` is an optional CPU allocation mode,
not a way to change the frozen configuration of an existing run.

## 4. Generator configuration and frozen replay

AIRSS YAML accepts `seed_cell`. TCSP YAML accepts `resource_root`, `database`, `template_dir`, `embeddings`,
`model_dir`, `tokenizer_dir`, and `save_metadata`.
See [Installation](installation.md) for path resolution. Unknown keys are rejected.

Generation count, `--topn`, relaxation settings, and execution settings belong on the CLI, not in Generator YAML.
Effective configuration and input/resource hashes are frozen when the run is prepared.
Adapter authors can use the [Generator contract](design/generator-contract.md); existing AIRSS/TCSP commands are unchanged.
For independent task IDs and Generator conditions, choose a paired model/task YAML in [lesson 01](../examples/01-prepare-inputs/README.md).
Each version-1 task row specifies a unique `task_id`, a supported `generation_mode` and its `conditions`.
The task reads `generator_config` relative to its own directory. The model YAML resolves local assets and
`runtime.python` against its own directory. Use `runtime.device` for sampling and CLI `--device` for relaxation.
Generation resources and opt-in external Python use the resource YAML [runtime block](design/generator-runtime.md).
Changing the external YAML afterward does not change `resume`.

To relax an existing frozen library in a **new** run:

```bash
matcsg run --formula Si --input-candidates outputs/si-generation \
  --num-structures 1 --backend symmetrix --model "$MODEL_PATH" \
  --output-dir outputs/si-replay --run-dir runs/si-replay
```

The normal library layout is `LIBRARY_ROOT/FORMULA/generation/*.cell`.
A supported workflow control directory can also identify its generation outputs.
Replay freezes file hashes and preserves candidate names; it does not regenerate candidates or load Generator YAML.
`--input-candidates` requires an explicit `--backend`; it relaxes frozen candidates without generation.
Do not combine it with `--generate-only`, `--topn`, or `--generator-config`.

## 5. Structure matching and result interpretation

### Prepare local references

Matching needs a separate CSV containing `formula` and `reference_cif`:

```csv
formula,reference_cif
Si,references/Si.cif
```

For this custom Si example, create `examples/references.csv` and provide its CIF before using the commands below. In that CSV, this relative CIF path means `examples/references/Si.cif`.
Prepare a real reference structure; MATCSG does not create a scientific reference merely from a formula.
Duplicate normalized formula/reference pairs are rejected.

For an offline standard dataset, after preparing local reference CIFs:

```bash
matcsg dataset build examples/01-prepare-inputs/formulas.csv \
  --reference-dir examples/references --output-dir datasets/local
```

For formula-only input, `--reference-dir` searches names such as `ref_Si.cif` and `ref_C.cif`
(or `ref_<formula>__<material_id>.cif` when an ID is present). These names differ from the arbitrary explicit paths
accepted in a `reference_cif` column. If the input already has that column, its paths take precedence.
Every requested row must resolve to a local structure. Explicitly add `--from-mp` and set `MP_API_KEY`
only when online Materials Project lookup is intended. Matching an existing reference CSV does not require an API key.
`matcsg benchmark --help` documents the separate benchmark-building interface; a local benchmark source CSV may
still require MP lookup to fill missing structures. `getref` is a separate reference-enrichment command;
by default it can update its input CSV, so use `--output-csv` when preserving the original is required.

### Match both stages

After the corresponding run has committed results:

```bash
matcsg match --run runs/si-relax --csv examples/references.csv \
  --stage both --output reports/si-both/matches.csv \
  --structures-output-dir outputs/si-matched
```

The explicit `--run` is a **control directory**, not an arbitrary folder of uncommitted CELL/RES files.
Evaluation does not generate or relax structures and does not choose runs by modification time.

- `--stage generation`: compare committed initial structures, regardless of the final relaxation convergence state.
- `--stage relax` (default): compare only verified `CONVERGED` results.
- `--stage both`: produce distinct initial/relaxed rows, grouped together by formula/reference/stage.
- Omit `--structures-output-dir` to write reports only. Supplying it copies just the matched structures under
  `DIR/generation/FORMULA/` and `DIR/relax/FORMULA/`; no extra save flag is needed.

Default `--top-n` is `all`. A positive numeric `--top-n` is allowed **only** for `--stage relax`:

```bash
matcsg match --run runs/si-relax --csv examples/references.csv \
  --stage relax --top-n 1 --output reports/si-best/matches.csv
```

Candidates are ranked by enthalpy per atom. If fewer than the requested number of valid converged candidates exist,
that condition is recorded rather than silently evaluated as a complete top-N set.

### Matching tolerances

```bash
matcsg match --run runs/si-relax --csv examples/references.csv \
  --stage both --ltol 0.2 --stol 0.3 --angle-tolerance 5 \
  --output reports/si-tolerances/matches.csv
```

The current matcher checks reduced composition with species labels and calls pymatgen `StructureMatcher.get_rms_dist`.
Primitive-cell handling, volume scaling, and supercell attempts are enabled.
`ltol` is a relative lattice-length tolerance; `stol` is a dimensionless site-distance tolerance normalized by
pymatgen's characteristic free length, **not angstroms**; angle tolerance is in degrees.
Distances in the report are normalized matcher distances. Do not assume the RMS route has exactly the same
acceptance behavior as a separate historical `StructureMatcher.fit` analysis.

### Reports and counting units

The command writes these files beside the requested main CSV:

| File | Meaning |
|---|---|
| `matches.csv` (the chosen `--output`) | Candidate-stage rows, including errors and unknown outcomes |
| `formula_summary.csv` | Counts/status for each formula + reference + stage group |
| `success.csv` | All candidate rows belonging to successful groups, including any nonmatching rows in those groups |
| `fail.csv` | Rows belonging to fully evaluated groups with no matching candidate |

Group status is `success` if at least one candidate matches, `unknown` if no match is established and a row has
an unknown outcome, otherwise `fail`. Missing references, invalid records, parse/matcher errors, and no eligible
candidates must not be converted into geometric mismatches. Unknown groups remain in the main report and summary;
they are absent from the success/fail split.

A **candidate match rate** counts evaluated candidate-stage comparisons. A **formula success rate** counts
formula/reference/stage groups with at least one match. Never count candidate rows in `success.csv` as the number
of successful formulas, combine stages into one unlabeled denominator, or silently count unknown groups as failures.
Use separate output directories for separate match reports; their default summary filenames are shared.

### Rank converged structures

When at least one converged result exists:

```bash
matcsg select --run runs/si-relax --formula Si --top-n 1 \
  --output reports/si-selection.csv --cp outputs/si-selected
```

Selection reads verified converged results and ranks enthalpy per atom. It reports an error if fewer than N exist.
Unlike `match --structures-output-dir`, `select --cp` copies selected results regardless of reference matching.

## 6. Status, preview, and recovery

```bash
matcsg status runs/si-relax --json
matcsg status runs/si-relax --watch
matcsg resume runs/si-relax --workers 1
```

`status` reads recorded progress; it does not repair or advance a run. `--watch` exits when tasks reach terminal
states; Ctrl-C stops only the monitor. `--json` and `--watch` cannot be combined.

`resume` keeps the original effective model, generator resources, hashes, stopping budget, and scientific settings.
It does not accept a new model or a larger `--num-structures`. To change those, create a new run with fresh paths.
Do not modify or delete committed input/result files to force a retry; integrity errors need investigation.
Do not start two writers for the same formula.

Preview a new generation run without starting workers:

```bash
matcsg run --generator airss --formula Si --seed-cell examples/01-prepare-inputs/si.cell \
  --generate-only --num-structures 1 --dry-run \
  --output-dir outputs/si-preview --run-dir runs/si-preview
```

The next command depends on what you previewed.

| Preview | What is saved | How to start |
| --- | --- | --- |
| Manual `run --dry-run` | A control directory with the original settings | Use `matcsg resume runs/si-preview` for the example above. Repeating `run` with the same directory fails. |
| [Automatic](automatic-computing.md#command-line) `run --auto-optimize --dry-run` | A plan is printed. No run or calibration starts. | Repeat `run` without `--dry-run`. |
| `resume RUN --dry-run` | Reads the saved run and checks the execution request | Remove `--dry-run` from `resume`. Omit `--workers` for an automatic run. |

For a complete CPU example that uses a manual preview, see [Generate and match NaCl](cli-parameters.md#example).

### Slurm

Use a shared checkout/environment and paths visible on compute nodes. Replace the partition with a real cluster value:

```bash
matcsg resume runs/si-preview --executor slurm --workers 2 \
  --partition YOUR_PARTITION --cpus-per-task 1 --mem 4G --dry-run
```

Remove `--dry-run` only when ready to submit. This command does not convert a generation-only run into a relaxation run.
For relaxation, prepare a run with the desired backend/model first. `--activate-script` can point to a compute-node
activation script. Slurm resource options are invalid with the local executor.
CUDA requires an explicit `--gres` request; each task must have sufficient CPUs for its OMP/MKL budget.
Slurm examples are interface examples, not a validated cluster configuration for every site.

## 7. Output directories, records, and logs

```text
OUTPUT/
  FORMULA/
    FORMULA.cell                         # AIRSS formula seed, when applicable
    generation/CANDIDATE.cell             # committed initial input
    relax/BACKEND/RUN_ID/                 # absent for pure generation
      CANDIDATE.res                      # converged result
      fail/                              # nonconverged/invalid artifacts
      ap.log
      run.json
      summary.json
      packed.res                         # committed converged results at stop/completion
CONTROL/
  run.json                               # effective configuration and hashes
  inputs/
  FORMULA/
    records/a00000001.json                # authoritative candidate commit
    progress.json                        # progress cache
    worker.log
    generation.log                       # generation/preparation log for pure runs or TCSP preparation
    .prepared/                           # frozen TCSP library, when applicable
    .work/                               # temporary execution/recovery workspace
```

`--output-dir` and `--run-dir` select different roots. New runs use this default layout:

```text
TASK_ROOT/
  outputs/RUN_ID/FORMULA/...
  runs/RUN_ID/run.json
```

The same `RUN_ID` is stored in the manifest and used for both default directories. Root selection:

| Input | Default task root |
|---|---|
| One or repeated `--formula` | Launch working directory |
| One `--csv` | Resolved CSV file's parent |
| Repeated `--csv` | Each resolved CSV's own parent, one run per CSV |
| Explicit AIRSS `--seed-cell`, without CSV or replay | Resolved seed file's parent |

CSV takes priority over an explicit seed. A seed supplied only through YAML does not anchor directories.
TCSP configuration, models and replay libraries do not anchor directories. Relative explicit paths are interpreted
from the launch directory; `~` is expanded. CSV/seed symlinks use the actual input file's parent.

| Explicit directories (one CSV or a formula list) | Structures | Control |
|---|---|---|
| Neither | `TASK_ROOT/outputs/ID` | `TASK_ROOT/runs/ID` |
| Output only | Exact `--output-dir` | `TASK_ROOT/runs/ID` |
| Run only | `TASK_ROOT/outputs/ID` | Exact `--run-dir` |
| Both | Exact `--output-dir` | Exact `--run-dir` |

For multiple CSVs, each explicit directory is a container: append each run's independent ID to it. For example:

```bash
matcsg run --csv datasets/a.csv --csv datasets/b.csv --num-structures 1
# datasets/outputs/ID_A and datasets/runs/ID_A; likewise ID_B (two independent runs)
matcsg run --csv datasets/a.csv --csv datasets/b.csv --output-dir outputs --run-dir runs
# outputs/ID_A, runs/ID_A, outputs/ID_B, runs/ID_B (relative to launch directory)
```

Normal existing parent directories are allowed; conflicting run or formula directories and unsafe paths are
rejected. Nothing is overwritten, merged or implicitly resumed. A manual `run --dry-run` creates the control
directory and freezes its inputs; it skips local execution or previews Slurm submission. Use the printed control path
with `status`, `resume`, `select` and `match`. Recovery and workers use saved absolute paths and frozen mode/config;
they do not infer new directories from their current working directory.
For non-generation runs, `ap.log` belongs to the public relaxation run directory.
For pure generation and TCSP preparation, `generation.log` is in the formula's control directory.
A candidate becomes committed only when its result JSON exists; arbitrary files left in workspaces are not evaluation inputs.

New runs use `input_path`/`input_sha256` and one public `generation/` copy, not `generation-orig/`.
Diagnostic input copies in `fail/`, TCSP's frozen preparation library, and AIRSS internal `*-orig.cell` are different artifacts.
Native candidate filenames are preserved; the attempt number is an internal record index.
Formula workflows use schema 3. Explicit task runs use schema 4 and group outputs under `tasks/TASK_ID/`.
Check the record version before resuming older runs.
Keep old records and structures unchanged; moving a project/data root can invalidate stored absolute paths.
Structure output paths containing symlinks are rejected by current integrity checks.

## 8. Parameters and common confusions

Without `--backend`, generation is the default; `--generate-only` is optional and conflicts with `--backend`.
`--model`, `--calculator`, `--optimizer`, `--fmax`, `--max-iterations`, `--pressure`, `--device`, `--batch-size`
and `--keep-trajectories` require an explicit backend, even when their supplied value equals the relaxation default.
OMP/MKL, workers and generation budgets remain usable without a backend.

**Behavior changes:** old commands relying on implicit relaxation must add `--backend`; repeated CSVs now create
independent runs rather than one merged formula list. Existing run configurations are unchanged by `resume`.

| Option/concept | Actual meaning |
|---|---|
| `--num-structures` | Attempts per formula for AIRSS, retained candidate cap for TCSP, requested samples per input for PyXtal, MatterGen and CrystalFlow |
| `--topn` | TCSP template-formula count, default 10; only direct TCSP generation |
| `--top-n` | Separate selection/matching option; numeric matching limit applies only to relax |
| `--workers` | Manual worker limit per run across formulas or tasks. Use 1 for local CUDA. Omit for automatic planning and recovery |
| `--omp-threads`, `--mkl-threads` | Per-task CPU thread settings, default 1 each |
| `--chunk-size` | Maximum candidates handled in an AP invocation/batch, default 1; not independent formula concurrency |
| `--candidate-timeout` | Default 600 seconds per candidate multiplied by AP batch size; also the single TCSP preparation timeout |
| `--max_running_time` | Total time budget per formula or task in seconds. Keep the underscores |
| `--fmax`, `--max-iterations` | Force threshold (0.1 eV/Å) and optimizer step limit (200) |
| `--pressure` | External pressure in GPa, default 0.001. [Zero fixes the cell with the tested ASE runner](installation.md#airsspy-and-zero-pressure-relaxation). |
| `--keep-trajectories` | Publish optional trajectory artifacts; not enabled by default |
| `DONE` | Stopping condition satisfied; no promise of convergence, reference matching, or a ground state |
| `NONCONVERGED` | A candidate did not converge; distinct from a formula-level environment failure |
| `inputs_exhausted` | Finite TCSP/replay inputs completed; can be normal even below the requested cap |

A two-step smoke test checks execution, not physical convergence. A matched generated structure is a geometric result,
not proof of a relaxed energetic ground state. Use [installation troubleshooting](installation.md#6-common-environment-problems)
and the recorded `reason`/logs when interpreting failures.

Return to the [homepage](../README.md).
