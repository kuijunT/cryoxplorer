# Generator Adapter contract

The fixed-formula contract introduced in P1 remains supported through two execution protocols.
P2 adds explicit task identities, declared generation modes and mixed-composition candidate management;
see [Task contract](task-contract.md) for the versioned input, optional Adapter callbacks and storage rules.
AIRSS and TCSP themselves still support formula mode only.

## Registration and configuration

`generation/registry.py` contains one static mapping:

```python
GENERATORS = {
    "airss": GeneratorSpec("seed", "cryoxplorer.generation.airss"),
    "tcsp": GeneratorSpec("candidates", "cryoxplorer.generation.tcsp.preparation"),
    "pyxtal": GeneratorSpec("candidates", "cryoxplorer.generation.pyxtal"),
    "mattergen": GeneratorSpec("candidates", "cryoxplorer.generation.mattergen",
        modes=("unconditional", "chemical_system"), external_adapter="cryox_mattergen",
        devices=("cuda",), requires_external_python=True),
    "crystalflow": GeneratorSpec("candidates", "cryoxplorer.generation.crystalflow",
        modes=("formula", "unconditional"), external_adapter="cryox_crystalflow",
        devices=("cuda",), requires_external_python=True),
}
```

`generator_kind(name)` reads the protocol without importing the Adapter. `generator_adapter(name)` lazily
imports the selected module. Registry import and CLI argument construction do not load TCSP, BERTOS or PyTorch.
There is no entry-point discovery, inheritance requirement or separate scheduling framework.

PyXtal is an optional CPU/formula Candidates Adapter. It calls the upstream Python API in the existing bounded
preparation child and reuses CELL export, freezing and Records. It requests one sample by default, checks complete
cell counts and exact space group, and reports indexed errors for rejected samples. Unlike TCSP's native ranked
pool, its N limits construction requests; it does not replenish rejected samples. Its original algorithm and tables
remain third-party PyXtal assets, identified with the installed version and file hashes.
MatterGen/CrystalFlow use external Candidates Adapters following native GPU verification. Their descriptors require
`runtime.python` using `requires_external_python=True` (default False for existing Adapters). Preflight skips replay,
then rejects unsupported formula input or a missing required interpreter before publishing a new run.
Local model assets are checked in `deep_resources.py`; the small `external/generators` package samples and writes
CELL and optional EXTXYZ trajectories without importing Core. Core verifies the model manifest, declared resource hashes
and installed Adapter source bytes. The [model catalog](../../src/cryoxplorer/generation/models.py) maps each official
checkpoint to one mode and one ordered tuple of conditions. The [parameter schema](../../src/cryoxplorer/generation/parameters.py)
also drives the Workbench. PyXtal resolves structured lattice, site and distance inputs against the selected Hall setting.

Each Adapter provides these module-level functions:

| Function | Contract |
| --- | --- |
| `normalize_config(data, path, runtime_options)` | Validate algorithm-owned YAML fields and runtime overrides; return JSON-serializable effective settings with resolved resource paths. `path` is the absolute YAML location, including for an absent default YAML. |
| `resource_files(config)` | Return the required resource files as absolute `Path` objects, in deterministic order. Reject invalid resources during configuration validation. |
| `prepare(formula, template, workdir, config, num_structures=None)` | Prepare a seed or ordered finite CELL candidates inside the supplied workspace. Raise actionable exceptions on invalid input or empty generation. |

The common YAML loader (`config/generators.py:load_generator_config`) checks YAML syntax, mapping shape and
string keys, then calls the selected Adapter. Defaults, supported fields and resource layout belong to the
Adapter. Configuration normalization occurs only for new runs; resume uses the saved effective settings.

TCSP normalization owns the Workflow-facing `topn=10` default and positive-integer validation. An explicit
CLI/API `topn` overrides that default. `topn` remains prohibited in TCSP YAML, preserving the existing CLI/YAML
boundary. `prepare_run(topn=...)` remains a forwarding alias for existing callers; it assigns no default or
candidate-protocol policy. A different candidate Adapter receives no `topn` unless explicitly requested, and
can reject it. `load_generator_config(..., runtime_options={...})` delegates overrides to the selected Adapter.
The standalone scientific `TCSPGenerator.generate()` default is unchanged.

`generator_assets` routes resource discovery and uses the existing `records.digest` through
`hash_resource_files`. AIRSS declares no extra files here because Workflow separately freezes the selected
seed bytes and their hash, including `--seed-cell` overrides. TCSP declares its database, embeddings and the
existing direct files in model/tokenizer directories; its core additionally records selected template CIFs.
No recursive resource policy or new hash format is introduced.

## Seed/search protocol

Input: normalized fixed formula, frozen seed-template bytes, workspace, effective settings and optional count.
Output:

```python
{"kind": "seed", "seed": Path(".../Si.cell")}
```

The Adapter prepares the seed; **AP Search performs the actual search**. Generate-only runs use the existing
AP build-only option. Search/relax runs use the existing AP command. The shared formula loop maps output files,
validates results and commits Records. AIRSS seed directives, filenames, batch budgets and logs are unchanged.
Future seed Adapters must respect the existing frozen-template and `seed_cell` configuration convention.

## Finite-candidates protocol

Input: original formula spelling retained for generation, `template=None`, workspace, effective settings and
optional retention limit. The task/Records identity remains the normalized formula. Output:

```python
{
    "kind": "candidates",
    "cells": [Path(".../candidates/name.cell")],
    "resource_sha256": {"/absolute/resource": "sha256"},
    "generated_count": 3,
}
```

- `cells` is a nonempty ordered `list[Path]`, under `workdir/candidates`, with unique `.cell` names.
  Registry checks kind and basic return types; the preparation worker/frozen validator checks paths,
  existence, uniqueness, ownership and hashes. An invalid return raises an error; it is not silently skipped.
- Preserve a deterministic candidate order. A retention limit caps retained candidates, not the native
  algorithm's search effort. TCSP still generates its native ranked pool before truncation.
- `resource_sha256` must cover every declared asset with the frozen digest; it may also include selected
  templates. An Adapter with no resources can omit it. This identity check is part of reproducibility,
  not optional algorithm metadata.
- `generated_count` defaults to the retained count if omitted. Optional `candidate_errors` are recorded in
  `prepared.json`; algorithm-specific metadata and sidecars are not needed by the main workflow.
- Formula mode retains its requested composition: ingestion rejects mismatches. Unconditional and chemical-system
  tasks use declared mode-specific checks and store each candidate's actual composition instead. Both ingestion
  paths inspect input structures. Schema-3 GENERATED
  records retain their identity-only shape; schema-4 records store actual input composition.

`generation.worker` checks resources before/after preparation, hashes CELL files and atomically writes
`prepared.json`. `freeze_candidates` promotes `.preparing` to `.prepared`, or validates/reuses an existing
checkpoint. The formula loop copies ordered frozen inputs into existing batches. Generate-only mode commits
`GENERATED` without invoking AP Relax; relaxation uses existing AP Relax. Recovery ingests committed/complete
results first and replays only pending inputs. It never regenerates a successfully frozen library.

Formula locks, resource checks, candidate timeouts, terminal result JSON, publication intents and hash
validation stay in the existing Workflow/AP/Records layers. Do not replicate them in an Adapter.

## Shared CELL export

Use `generation.export.export_candidates(candidates, output_dir, save_metadata=False)`, where each candidate
contains a pymatgen `Structure` and optional `metadata`. The TCSP public import remains an alias:

```python
from cryoxplorer.generation.tcsp import export_candidates
```

The implementation was moved mechanically: same naming/order, ASE CASTEP writer, fractional coordinates,
precision, validation, exclusive creation and failure cleanup. It does not start CASTEP. Optional JSON is
written only on request and never read by frozen replay. The legacy empty-input error text still mentions TCSP
to preserve exception semantics. Tests compare CELL and JSON bytes against pre-P1 fixtures.

## Adding a fixed-formula Adapter

1. Add one Adapter module implementing the three functions above, with algorithm-local configuration policy.
2. Add a `GeneratorSpec` entry and, if needed, a default YAML under `cryoxplorer/config`.
3. Reuse shared CELL export and existing resource hashing. Keep scientific dependencies lazy until selected.
4. Test preparation failure, resources, retained order, freeze, generation/relaxation, and interruption recovery.

No new algorithm branch is required in the Workflow loop, AP, Records, local executor or Slurm. The test-only
`tests/fixtures/generators/p1_fake_adapter.py` demonstrates registration, YAML validation, resource identity,
shared export and real preparation-child execution. It is not shipped as a scientific Generator or registered
for normal CLI users. Tests register it in both the parent and preparation subprocess using a temporary hook.

The registry mapping now stores `GeneratorSpec` values instead of raw callables; code that directly modified
the internal mapping must use descriptors. Normal `prepare_generator`, TCSP export and CLI usage are preserved.
P2 reads the existing schema-3 contract alongside the new explicit schema-4 task contract; no historical data is migrated.


## P3 runtime extension

`GeneratorSpec` optionally declares `external_adapter` and supported `devices` (default CPU only).
The common YAML loader extracts one optional runtime block before Adapter normalization; runtime is not passed
as algorithm config. Default prepare signatures and return dictionaries are unchanged. External execution uses
the same Core finalizer and prepared checkpoint. See [Generator runtime](generator-runtime.md) for the isolated
Python/file contract, resource limits and lifecycle guarantees.
