# Usage

Install the required generator/runtime first: [Installation](installation.md).
Run examples from a source checkout and use fresh output/control directories for each new run.
Examples with `MODEL_PATH`, resource YAMLs, or reference CIFs require those files to be prepared beforehand.

## 1. Generate structures for one formula

### AIRSS

Create the [Quick Start seed](../README.md#quick-start-one-airss-candidate), then run:

```bash
cryox run --generator airss --formula Si \
  --seed-cell examples/inputs/si.cell \
  --generate-only --num-structures 5 \
  --output-dir outputs/airss-si --run-dir runs/airss-si
```

AIRSS is the default generator. It uses external `ap` and `buildcell`, even for pure generation.
The seed contains AIRSS generation constraints; CryoXplorer inserts the requested formula.
`--num-structures 5` means up to five attempts for this formula, including generation failures.
It does not request five converged or reference-matching structures.

### TCSP

Use the [custom resource configuration](installation.md#3-tcsp-generator):

```bash
cryox run --generator tcsp --generator-config configs/tcsp.yaml \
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

## 2. Generate and relax

Select `--backend` explicitly and omit `--generate-only`. With `MODEL_PATH` pointing to a compatible local checkpoint:

```bash
cryox run --generator airss --formula Si \
  --seed-cell examples/inputs/si.cell --num-structures 1 \
  --backend symmetrix --model "$MODEL_PATH" --device cpu \
  --optimizer FIRE --fmax 0.1 --max-iterations 200 \
  --workers 1 --omp-threads 1 --mkl-threads 1 \
  --output-dir outputs/si-relax --run-dir runs/si-relax
```

For a TCSP full workflow, keep its Generator configuration:

```bash
cryox run --generator tcsp --generator-config configs/tcsp.yaml \
  --formula SrTiO3 --topn 1 --num-structures 1 \
  --backend symmetrix --model "$MODEL_PATH" --device cpu \
  --fmax 0.1 --max-iterations 200 --workers 1 \
  --output-dir outputs/srtio3-relax --run-dir runs/srtio3-relax
```

TCSP relaxation uses `ap` even though its pure generation path does not.
Defaults are FIRE, `fmax=0.1 eV/angstrom`, 200 optimizer steps, and `--pressure 0.001` in GPa.
`--model` and `--calculator` are mutually exclusive.

Other supported presets, after separately installing their runtimes:

```bash
cryox run --formula Si --seed-cell examples/inputs/si.cell --num-structures 1 \
  --backend ase --model "$MODEL_PATH" \
  --output-dir outputs/si-ase --run-dir runs/si-ase

cryox run --formula Si --seed-cell examples/inputs/si.cell --num-structures 1 \
  --backend torch_sim --model "$MODEL_PATH" --device cpu \
  --output-dir outputs/si-torchsim --run-dir runs/si-torchsim
```

Symmetrix supports `--device cpu` and `--device cuda`; it does not accept `cuda:0`.
Torch-sim also accepts `cuda:N`. Only torch-sim supports `--batch-size` values above 1, and its vectorized batch
option applies to relaxation/replay. These are separate from `--chunk-size`.
For local CUDA execution, use `--workers 1`. Slurm CUDA jobs require explicit `--gres` resources.
Neither selecting a CUDA backend nor displaying its name validates CUDA runtime/model compatibility.

## 3. CSV batches

Generation needs a CSV with a `formula` header:

```bash
mkdir -p examples
cat > examples/formulas.csv <<'CSV'
formula
Si
C
CSV

cryox run --csv examples/formulas.csv --generator airss \
  --seed-cell examples/inputs/si.cell --generate-only --num-structures 2 \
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
Adapter authors can use the [Generator contract](generator-contract.md); existing AIRSS/TCSP commands are unchanged.
For independent task IDs and Adapter-declared conditions, use the separate [task-config interface](task-contract.md).
Generation resources and opt-in external Python use the resource YAML [runtime block](generator-runtime.md).
Changing the external YAML afterward does not change `resume`.

To relax an existing frozen library in a **new** run:

```bash
cryox run --formula Si --input-candidates outputs/si-generation \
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

For a CSV at `examples/references.csv`, this relative CIF path means `examples/references/Si.cif`.
Prepare a real reference structure; CryoXplorer does not create a scientific reference merely from a formula.
Duplicate normalized formula/reference pairs are rejected.

For an offline standard dataset, after preparing local reference CIFs:

```bash
cryox dataset build examples/formulas.csv \
  --reference-dir examples/references --output-dir datasets/local
```

For formula-only input, `--reference-dir` searches names such as `ref_Si.cif` and `ref_C.cif`
(or `ref_<formula>__<material_id>.cif` when an ID is present). These names differ from the arbitrary explicit paths
accepted in a `reference_cif` column. If the input already has that column, its paths take precedence.
Every requested row must resolve to a local structure. Explicitly add `--from-mp` and set `MP_API_KEY`
only when online Materials Project lookup is intended. Matching an existing reference CSV does not require an API key.
`cryox benchmark --help` documents the separate benchmark-building interface; a local benchmark source CSV may
still require MP lookup to fill missing structures. `getref` is a separate reference-enrichment command;
by default it can update its input CSV, so use `--output-csv` when preserving the original is required.

### Match both stages

After the corresponding run has committed results:

```bash
cryox match --run runs/si-relax --csv examples/references.csv \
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
cryox match --run runs/si-relax --csv examples/references.csv \
  --stage relax --top-n 1 --output reports/si-best/matches.csv
```

Candidates are ranked by enthalpy per atom. If fewer than the requested number of valid converged candidates exist,
that condition is recorded rather than silently evaluated as a complete top-N set.

### Matching tolerances

```bash
cryox match --run runs/si-relax --csv examples/references.csv \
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
cryox select --run runs/si-relax --formula Si --top-n 1 \
  --output reports/si-selection.csv --cp outputs/si-selected
```

Selection reads verified converged results and ranks enthalpy per atom. It reports an error if fewer than N exist.
Unlike `match --structures-output-dir`, `select --cp` copies selected results regardless of reference matching.

## 6. Status, preview, and recovery

```bash
cryox status runs/si-relax --json
cryox status runs/si-relax --watch
cryox resume runs/si-relax --workers 1
```

`status` reads recorded progress; it does not repair or advance a run. `--watch` exits when tasks reach terminal
states; Ctrl-C stops only the monitor. `--json` and `--watch` cannot be combined.

`resume` keeps the original effective model, generator resources, hashes, stopping budget, and scientific settings.
It does not accept a new model or a larger `--num-structures`. To change those, create a new run with fresh paths.
Do not modify or delete committed input/result files to force a retry; integrity errors need investigation.
Do not start two writers for the same formula.

Preview a new generation run without starting workers:

```bash
cryox run --generator airss --formula Si --seed-cell examples/inputs/si.cell \
  --generate-only --num-structures 1 --dry-run \
  --output-dir outputs/si-preview --run-dir runs/si-preview
```

`run --dry-run` still validates inputs and **creates the control directory** with frozen configuration.
It is not a no-write operation. Continue a prepared preview with `cryox resume runs/si-preview`;
do not repeat `run` against that control directory.

### Slurm

Use a shared checkout/environment and paths visible on compute nodes. Replace the partition with a real cluster value:

```bash
cryox resume runs/si-preview --executor slurm --workers 2 \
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
cryox run --csv datasets/a.csv --csv datasets/b.csv --num-structures 1
# datasets/outputs/ID_A and datasets/runs/ID_A; likewise ID_B (two independent runs)
cryox run --csv datasets/a.csv --csv datasets/b.csv --output-dir outputs --run-dir runs
# outputs/ID_A, runs/ID_A, outputs/ID_B, runs/ID_B (relative to launch directory)
```

Normal existing parent directories are allowed; conflicting run or formula directories and unsafe paths are
rejected. Nothing is overwritten, merged or implicitly resumed. `--dry-run` still creates the validated control
run and freezes its inputs; it skips local execution or previews Slurm submission. Use the printed control path
with `status`, `resume`, `select` and `match`. Recovery and workers use saved absolute paths and frozen mode/config;
they do not infer new directories from their current working directory.
For non-generation runs, `ap.log` belongs to the public relaxation run directory.
For pure generation and TCSP preparation, `generation.log` is in the formula's control directory.
A candidate becomes committed only when its result JSON exists; arbitrary files left in workspaces are not evaluation inputs.

New runs use `input_path`/`input_sha256` and one public `generation/` copy, not `generation-orig/`.
Diagnostic input copies in `fail/`, TCSP's frozen preparation library, and AIRSS internal `*-orig.cell` are different artifacts.
Native candidate filenames are preserved; the attempt number is an internal record index.
Only schema-3 workflow records are accepted by the current path. No old-record migration/resume compatibility is promised.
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
| `--num-structures` | Per-formula attempts for AIRSS; retained candidate cap for TCSP; not a convergence target |
| `--topn` | TCSP template-formula count, default 10; only direct TCSP generation |
| `--top-n` | Separate selection/matching option; numeric matching limit applies only to relax |
| `--workers` | Formula-level concurrency; local CUDA requires 1 |
| `--omp-threads`, `--mkl-threads` | Per-task CPU thread settings, default 1 each |
| `--chunk-size` | Maximum candidates handled in an AP invocation/batch, default 1; not independent formula concurrency |
| `--candidate-timeout` | Default 600 seconds per candidate multiplied by AP batch size; also the single TCSP preparation timeout |
| `--max_running_time` | Per-formula total wall-time budget in seconds; the spelling uses underscores |
| `--fmax`, `--max-iterations` | Force threshold and optimizer-step limit; defaults 0.1 and 200 |
| `--pressure` | External pressure in GPa, default 0.001 |
| `--keep-trajectories` | Publish optional trajectory artifacts; not enabled by default |
| `DONE` | Stopping condition satisfied; no promise of convergence, reference matching, or a ground state |
| `NONCONVERGED` | A candidate did not converge; distinct from a formula-level environment failure |
| `inputs_exhausted` | Finite TCSP/replay inputs completed; can be normal even below the requested cap |

A two-step smoke test checks execution, not physical convergence. A matched generated structure is a geometric result,
not proof of a relaxed energetic ground state. Use [installation troubleshooting](installation.md#6-common-environment-problems)
and the recorded `reason`/logs when interpreting failures.

Return to the [homepage](../README.md).
