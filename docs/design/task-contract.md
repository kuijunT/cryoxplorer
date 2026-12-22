# Generation tasks and candidate contract (P2)

CryoXplorer keeps the existing formula/CSV interface and adds an explicit `run --task-config FILE` interface.
A task has an independent ID and Generator-defined conditions; each candidate has its own actual composition.
AIRSS, PyXtal and TCSP accept formula mode. MatterGen accepts chemical-system, unconditional and property modes.
CrystalFlow accepts formula, unconditional and property modes. Each checkpoint declares its exact
[condition keys](../generation-controls.md), including the complete cell composition for pressure-guided CSP.

## Input and execution

A version-1 task YAML selects one Generator and resource configuration for a run, and one or more task requests:

```yaml
version: 1
generator: airss
generator_config: airss.yaml
tasks:
  - task_id: silicon-search-001
    generation_mode: formula
    conditions:
      formula: Si
```

`airss.yaml` uses the existing resource convention, for example `seed_cell: seed.cell`, with the path resolved
relative to that resource YAML. `generator_config` is relative to the task YAML. If omitted, the Generator's
existing packaged default is used. Optional `generator_options: {topn: 3}` routes runtime overrides to the
selected Adapter (TCSP in this example); it does not make `topn` valid for AIRSS or arbitrary Adapters.
Unknown root/task fields, duplicate/reserved/unsafe IDs, unsupported modes and malformed YAML are rejected
before run creation. IDs must be safe single path components, at most 128 characters, and unique within a run.

With AIRSS/AP already installed and a valid seed prepared:

```bash
cryox run --task-config tasks.yaml --num-structures 1 \
  --run-dir runs/task-demo --output-dir outputs/task-demo
cryox status runs/task-demo --json
cryox resume runs/task-demo
```

Without `--backend`, only generation is requested. Add the same backend/model options used by formula runs
to enable relaxation. Do not combine `--task-config` with formula/CSV, generator, generator-config, topn, seed
or replay flags: the task YAML owns the Generator request. Put resource locations in the resource YAML and
algorithm runtime overrides in `generator_options`. Budgets, threads, executors and relaxation stay on the CLI.
Default control/output roots are the actual task YAML parent's `runs/ID` and `outputs/ID`; explicit directories
retain exact-path semantics. Saved absolute paths and modes govern resume.

## Identity and conditions

| Field | Meaning |
| --- | --- |
| `run_id` | One immutable CryoXplorer run; multiple task requests may share it. |
| `task_id` | Execution/lock/storage identity, independent of chemistry. |
| `generator` | Algorithm selected by the same P1 registry; one per task-config run. |
| `generation_mode` | `formula`, `chemical_system`, `unconditional` or `property`, only if declared by the Adapter. |
| `conditions` | Validated, normalized, JSON-safe input interpreted by the Adapter. |
| `candidate_id` | Native CELL filename stem, unique within its task. The full identity is `(run_id, task_id, candidate_id)`. |
| `composition` | Actual elemental counts read from CELL/verified RES, never copied from a declared formula or metadata. |
| `input_composition` | Actual initial CELL counts; relaxation must preserve these counts for schema-4 candidates. |
| `reduced_formula` | Composition grouping label, including equivalent formula-unit multiples. |

Chemical systems are not parsed as formulas. Unconditional requests use empty conditions, not a placeholder
formula. Property names and permitted combinations are Adapter-specific; unsupported constraints must fail.
Task keys are written canonically and worker indices follow saved task-key order. Task identity and conditions
are protected by the run hash and a per-candidate task-request hash.

## Minimal Adapter extension

Reuse the P1 `normalize_config`, `resource_files`, shared CELL export and resource hashes. A descriptor can declare:

```python
GeneratorSpec("candidates", "package.adapter", ("formula", "chemical_system", "unconditional", "property"))
```

Additional functions for non-formula requests:

```python
normalize_conditions(mode, conditions, config) -> dict
prepare_task(request, template, workdir, config, num_structures=None) -> dict
validate_candidate(mode, conditions, info) -> None  # raise ValueError on violation
```

`request` contains task_id, generator, generation_mode and normalized conditions. `info` contains actual
composition, atom_count and reduced_formula. Conditions are normalized/validated before task publication and
checked before task preparation. Candidate conditions are checked against actual input structures. Adapters validate the constraints that can be checked from these descriptors. Property conditioning must
only be declared when the Generator actually accepts that input; it does not prove the generated material
achieves the requested electronic/thermodynamic property. Core provides no property predictor or DFT validation.

The return protocol remains `kind`, ordered nonempty `cells`, resource_sha256 and optional generated_count /
candidate_errors. All cells must be unique regular files under `workdir/candidates`. Internal metadata is optional.
For formula-only Adapters without new callbacks, the registry validates the single formula condition and
forwards to the original `prepare(formula, ...)`. Both AIRSS seed/search and TCSP finite candidates are retained.

The executable example is test-only: `tests/fixtures/generators/p2_fake_adapter.py`. It supports exact Li/O
chemical systems, unconditional sampling and a structural `max_atoms` property. Its capabilities do not claim
that installed scientific models can generate or predict these properties.

## Storage and Records

| Contract | Existing formula runs | New task runs |
| --- | --- | --- |
| Run schema / kind | 3 / workflow | 4 / generation-tasks |
| Task index | spec.formulas | spec.tasks mapping; no spec.formulas placeholder |
| Control | RUN/FORMULA | RUN/TASK_ID |
| Public structures | OUTPUT/FORMULA | OUTPUT/tasks/TASK_ID |
| Frozen identity | prepared.json formula | prepared.json task_id, plus actual per-entry input information |
| Terminal commits | records/a00000001.json, schema 3 | same transaction/file naming, schema 4 with task/resource/composition identity |

Both public stores retain `generation/` and `relax/BACKEND/RUN_ID/` underneath their identity directory.
A candidate's immutable input SHA256, paths, source resource identity, status and reason are recorded. Schema-4
records add run_id, task_id, task_config_hash, generator, generation_mode, generator_assets, actual composition,
atom count and input_error. Unparseable INVALID inputs cannot have a fabricated composition. Reserved identity /
composition fields cannot be supplied as metadata.

The same Records commit implementation persists an intent, publishes missing verified artifacts, commits
terminal JSON last, and removes the intent. Task intents additionally identify their run/task/configuration.
No schema-3 data is rewritten, and no task migration is required. `run_formula` remains the formula entry;
`run_task` calls the same locked loop for schema-4. Imported historical runs remain governed by their existing
read-only policy.

## Validation, counts and recovery

CELL inspection checks a real readable structure, valid elements/atom count, finite nonsingular 3D lattice,
finite positions and periodic boundary conditions. Formula mode compares reduced compositions; formula-unit
multiples are valid. Non-formula candidate conditions are checked by the selected Adapter. Schema-4 relaxation
endpoints must preserve initial elemental counts, not merely match another candidate's composition.

Finite candidate inputs are checked before AP Relax; invalid entries are recorded as INVALID and not passed
to AP. AIRSS Search performs internal generation/relaxation itself; Core applies the shared checks when those
results are ingested. Generate-only ingestion now also rejects malformed/wrong-composition CELLs. Valid
schema-3 GENERATED records keep their original identity-only shape; schema-4 GENERATED records include actual
composition. Historical committed records are not re-ingested or rewritten.

| Counter | Meaning |
| --- | --- |
| requested_count | CLI processing/retention cap; null means the finite pool, not a promised number of valid structures. |
| produced_count | Number of actual returned files in the frozen pool, including invalid entries. |
| generator_reported_count | Optional count reported by the Generator before retention; provenance, not an independently measured count. |
| valid_candidate_count | Frozen entries passing input structure/condition validation. |
| committed_count / attempted | Terminal candidate records, including INVALID and other failure states. |
| generated | GENERATED terminal records, not the total pool size when relaxation is enabled. |
| converged_count / converged | Verified CONVERGED endpoints. |

DONE means the finite pool/count budget has been processed, not scientific prediction success. A short pool
ends with `inputs_exhausted`; partial/all invalid pools keep explicit failure counts (all invalid may still be
DONE with valid_candidate_count=0). Empty output or Generator exceptions fail preparation. Time budget and
cancellation stop the task using existing reasons; missing interrupted endpoints remain pending for replay.

| Interruption | Recovery |
| --- | --- |
| Before a complete prepared checkpoint | Uncommitted staging may be discarded and preparation retried. |
| Prepared checkpoint exists before promotion | Verify and promote it; do not generate again. |
| Frozen pool exists | Reverify identity/content/resources and reuse it. |
| RES exists without terminal JSON | Ingest the verified result before running pending inputs. |
| Publication intent/partial artifacts exist | Check the same intent and hashes, publish remaining files, then commit JSON. |
| Terminal JSON exists, cache missing/corrupt | Rebuild counters from commits and skip completed candidates. |
| Changed resources/files or conflicting ownership | Reject; do not silently regenerate or overwrite. |

CPU slots, Slurm arrays, retries, AP timeouts/process groups and the P0 cancellation deadline are reused.
There is no additional scheduler or task state machine. Cancellation and resume are tested with real worker /
preparation subprocesses and a fake AP, not with a real scientific model.

## Composition-scoped evaluation

```bash
cryox match --run runs/task-demo --stage both --output reports/task-demo/matches.csv
# Optionally add --csv references.csv (formula,reference_cif) and/or --task-id silicon-search-001.
cryox select --run runs/task-demo --task-id silicon-search-001 --composition Si \
  --top-n 1 --output reports/task-demo/selected.csv
```

Matching only compares a candidate with references for its actual reduced composition. Missing references
produce `no_reference` and an unknown match label, never a geometric failure. A reference whose file composition
contradicts its CSV declaration produces `reference_error`. Ineligible/invalid candidates remain unevaluated.
New CSVs include task_id; legacy formula CSVs keep their existing columns. `formula_summary.csv` groups by
(task_id, actual composition, reference, stage); `task_summary.csv` counts distinct candidates, avoiding duplicate
counts from multiple references. Generation and relaxation remain separate stages.

Selection accepts converged verified candidates only. If a task contains more than one reduced composition,
`--composition` is mandatory: neither total nor per-atom energies justify a cross-composition stability ranking.
Numeric matching Top-N is likewise applied within composition groups. No formation-energy hull, chemical
potential correction or new stability model is implemented. The existing benchmark dataset builder remains
a formula/reference dataset tool; it is not reinterpreted as a mixed-composition stability benchmark.


## P3 generation resources

The task data model and schema remain unchanged. Optional process/device settings go in the referenced Generator
resource YAML's [runtime block](generator-runtime.md), not in task conditions. `generator_options` continues to
mean algorithm overrides (e.g. TCSP topn); runtime controls threads, visibility, timeout and opt-in Python.
