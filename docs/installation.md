# Installation

[中文](installation.zh-CN.md) · [Tutorial](README.md)

This guide covers a **source checkout**. Commands assume a shell with basic Linux tools.
External installation examples are not a tested, fully pinned clean-environment recipe.
No weights, template collection, or full computational environment are bundled with CryoXplorer.

## 1. Python environment and project

Use Python 3.12 or newer. Linux CPU workflows have been exercised; Windows, macOS, other Python versions,
and arbitrary GPU/runtime combinations have not been validated for the complete CryoXplorer workflow.
The local executor needs Linux affinity/process interfaces and `taskset` from util-linux.
Slurm is optional for local work.

Obtain the actual checkout/archive from the maintainers. If they provide a clone URL, use it explicitly:

```bash
# Set CRYOXPLORER_REPO_URL to the verified clone URL before running this command.
git clone "$CRYOXPLORER_REPO_URL" cryoxplorer
cd cryoxplorer
```

A future repository name is not a verified download address. From the checkout:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
cryox --version
python -m cryoxplorer --help
```

`pip install -e .` installs ASE, `mp-api`, pandas, pymatgen, Rich, and PyYAML.
The build backend requires setuptools >=68. There is no complete environment lockfile.
`.[test]` adds pytest; `.[tcsp]` adds the declared TCSP inference dependencies.

| Component | Installed by the base project? | Required for |
|---|---|---|
| Base Python libraries | Yes | CLI, structures, evaluation, datasets |
| AIRSS `buildcell` | No | AIRSS generation |
| AIRSSpy / `ap` | No | AIRSS generation; all Workflow relaxation/replay |
| TCSP inference Python dependencies | Only with `.[tcsp]` | TCSP generation |
| PyXtal 1.1.5 | Only with `.[pyxtal]` | CPU symmetry-constrained atomic generation |
| TCSP database, CIFs, BERTOS weights/tokenizer | No | TCSP generation |
| Symmetrix or MACE/torch-sim | No | The selected relaxation preset |
| Relaxation checkpoint | No | Model-based relaxation |
| Slurm commands | No | Cluster submission/status |
| Materials Project credentials/network | No | Explicit MP reference/benchmark requests |

Editable installation is recommended for development. The current package-data declaration includes both YAML
configuration and CELL seeds, including the default AIRSS `ref_seed.cell`. The examples pass an explicit
`--seed-cell` so users can inspect and change the generation constraints. Validate package resources whenever
building a release wheel; the source checkout does not include relaxation checkpoints or TCSP resources.

## 2. AIRSS generator

Two separate components are needed:

1. Install AIRSS's external `buildcell` using the instructions referenced by
   [AIRSSpy](https://github.com/zhubonan/airsspy).
2. Install AIRSSpy in the same environment as CryoXplorer so its `ap` executable is on `PATH`.

AIRSSpy's upstream installation example is:

```bash
python -m pip install airsspy
```

This is an upstream installation command, **not** a verified compatibility pin for this project.
The maintained environment used a locally patched AIRSSpy installation. Its cache behavior and error reporting
may differ from a newly downloaded release; a supported clean-install revision still needs to be established.
Do not assume that any package exposing `ap` implements the required API.

Verify the executable interface without launching a search:

```bash
command -v taskset
command -v buildcell
command -v ap
ap --help
ap run search --help
ap run relax --help
```

CryoXplorer uses `ap run search` with generation-only or ML options, and `ap run relax` for frozen candidates.
Pure AIRSS generation requires `ap` and `buildcell`, but does not initialize a relaxation model.
An alternate AP launcher can be selected with `--ap-executable /path/to/ap`.

AIRSS constraints belong in a seed CELL file. A small silicon example is in the
[Quick Start](../README.md#quick-start-one-airss-candidate).
You may pass it directly with `--seed-cell`, or create a custom YAML:

```yaml
# configs/airss.yaml; place si.cell in this same directory
seed_cell: si.cell
```

```bash
cryox run --generator airss --generator-config configs/airss.yaml \
  --formula Si --generate-only --num-structures 1 \
  --output-dir outputs/airss-custom --run-dir runs/airss-custom
```

A YAML-relative seed path is resolved against the YAML file's directory; `--seed-cell` overrides it.
Do not edit installed package files just to choose a seed.

## 3. TCSP generator

The adapter is based on [upstream TCSP](https://github.com/usccolumbia/TCSP).
CryoXplorer supplies the adapter code, not the upstream resource collection.
For original authorship, the adapted TCSP revision and TCSP/BERTOS paper citations, see
[References and attribution](references.md#tcsp-20-template-based-crystal-structure-prediction).

Install the optional Python dependencies:

```bash
python -m pip install -e '.[tcsp]'
```

The extra declares `torch>=2.6`, Transformers 5.22.1, tokenizers 0.23.1, safetensors 0.8.0,
Hugging Face Hub 1.31.0, and Click 8.4.2. These are the current project constraints, not a complete environment lock;
resolution on a fresh machine has not been verified here.

Obtain compatible resources following the upstream project instructions. Do not assume a source clone includes
all trained weights or CIFs. The adapter expects this layout by default:

```text
TCSP-resources/
  data/data.csv
  data/mixed_data4/                 # template CIF files referenced by the database
  data/matscholar-embedding.json
  BERTOS/trained_models/ICSD_CN/    # config and complete token-classification weights
  BERTOS/tokenizer/vocab.txt
```

Preserve the original vocabulary, including whitespace. The implementation expects a complete 14-label local
checkpoint and matching vocabulary; it refuses incompatible weights and unsupported oxidation-state cases.
Single-element replacement and the upstream fallback oxidation-state mapping are not supported by this adapter.
Inference uses local files and does not fetch missing checkpoints from the network.

Create your own configuration; the packaged default contains a developer-specific resource root and is not portable:

```bash
mkdir -p configs
cat > configs/tcsp.yaml <<'YAML'
resource_root: ../external/TCSP-resources
database: data/data.csv
template_dir: data/mixed_data4
embeddings: data/matscholar-embedding.json
model_dir: BERTOS/trained_models/ICSD_CN
tokenizer_dir: BERTOS/tokenizer
save_metadata: false
YAML
```

In this example the resources must already exist under `external/TCSP-resources` in the checkout.
`resource_root` is relative to the YAML directory. Other relative resource paths are relative to `resource_root`;
absolute paths are also accepted. `save_metadata` controls optional candidate sidecars, not execution/recovery.
Pass `--generator-config configs/tcsp.yaml` on each new TCSP run.

`topn`, candidate counts, threads, and relaxation options are CLI arguments, not Generator YAML fields.
Pure TCSP generation needs no AIRSS executable, `ap`, or relaxation checkpoint. TCSP generation **with relaxation**
still requires `ap` and the selected calculator. Start with one retained candidate and one worker.

## PyXtal generator (optional)

Use the existing Core Python environment (Python >=3.12). With that environment active:

```bash
uv pip install -e '.[pyxtal]'
python -c 'from pyxtal import pyxtal; print("PyXtal import OK")'
cryox run --generator pyxtal --generator-config examples/generators/pyxtal.yaml \
  --formula NaCl --num-structures 3 --run-dir runs/pyxtal-nacl --output-dir outputs/pyxtal-nacl
```

PyXtal requires no weights, GPU or AIRSS executable for pure generation. Its optional dependencies include symmetry
tables and structure-processing libraries. Inspect dependency changes before modifying an existing scientific environment.
The exercised Linux/Python 3.12.9 environment needed six new packages and no existing-package upgrades; this is not a
claim that every clean environment has been tested. Generation and real AP/Symmetrix relaxation were tested separately.
See [usage and count semantics](usage.md#pyxtal).

MatterGen and CrystalFlow require separate Python/Torch environments; do not add their incompatible Torch stacks to
Core. Use the verified setup and checkpoint hashes in the [model Generator report](../reports/implementation/p4-deep-generators-20261119/report.md).
The first-stage [preparation record](../reports/preparation/p4-20261118/report.md) preserves the complete uv commands,
including exact CUDA/PyG wheels. Its earlier GPU-blocked status is historical; the newer report records actual generation.

Pinned upstream sources are MatterGen `92423660a8bd70e83679086e88f88596d484dc16` (Python 3.10,
Torch 2.2.1/cu121) and CrystalFlow `9c25ff0245d787efd87c9d1d797a8968443608cc` (Python 3.11,
Torch 2.3.1/cu121). Check official project licenses and model terms; weights are not bundled or redistributed here.
After installing the upstream environments with uv, run from this checkout:

```bash
# Set MG_PYTHON and CF_PYTHON to the two independent env/bin/python paths.
uv pip install --python "$MG_PYTHON" --no-deps ./external/generators
uv pip install --python "$CF_PYTHON" --no-deps ./external/generators
"$MG_PYTHON" -I -c 'import cryox_mattergen'
"$CF_PYTHON" -I -c 'import cryox_crystalflow'
# Choose new inventory filenames; existing inventories are never overwritten.
"$MG_PYTHON" external/generators/record_environment.py /path/to/mg-environment.json
"$CF_PYTHON" external/generators/record_environment.py /path/to/cf-environment.json
```

The small local package installs no third-party dependencies and does not require Core. The inventory is a resource,
not an environment installer: inference rejects dependency changes. Reinstall this small package if its source changes;
Core compares installed Adapter source with the declared checkout files. Source checkouts, weights and inventories
must be readable on compute nodes. Use formally allocated compatible GPUs; no silent CPU inference fallback is enabled.
Keep Core installed with `uv pip install -e .`: this integration locates the declared external source files in the
checkout's `external/generators` directory. Standalone non-editable Core wheel deployment is not validated here.

## 4. Relaxation backends and model files

All Workflow relaxation requires AIRSSpy's `ap` ML interface and a separately prepared calculator environment.
Runs default to generation only. Select relaxation explicitly with `--backend symmetrix` (or another supported
backend). Relaxation defaults are CPU, FIRE, `fmax=0.1 eV/angstrom`, 200 steps, and `pressure=0.001 GPa`.
A model or other relaxation-only argument without `--backend` is an error; it does not enable relaxation.

### Model preparation

Obtain a trusted, compatible local checkpoint from its actual provider. For MACE models, consult the
[upstream MACE project](https://github.com/ACEsuit/mace) for model/runtime documentation.
This guide supplies no model download URL and does not identify an arbitrary local file as a particular foundation model.

```bash
export MODEL_PATH="$PWD/models/your-compatible-model.model"
test -f "$MODEL_PATH"
sha256sum "$MODEL_PATH"
```

Replace the filename with a real, already obtained checkpoint. Model weights are not installed by pip and `data/`
is ignored by this repository. Do not rely on a local developer's model file appearing in a fresh clone.
Use `--model "$MODEL_PATH"` explicitly. Symmetrix and torch-sim require local checkpoints rather than mutable model aliases.
Use only trusted model files; preserve their identity and checksum for reproducibility.

### Presets

| `--backend` | Calculator passed to AP | Device support in CryoXplorer |
|---|---|---|
| `symmetrix` | `ase:symmetrix:<local-model>` | `cpu`, `cuda`; no `cuda:N` |
| `ase` | MACE ASE calculator by default | `cpu` |
| `torch_sim` | `torch-sim:mace:<local-model>` | `cpu`, `cuda`, `cuda:N` |

For CPU Symmetrix, the [Symmetrix-XL upstream guide](https://github.com/bonan-group/symmetrix-xl)
provides the following starting point:

```bash
python -m pip install symmetrix-xl mace-torch
```

This external installation has not been validated from a clean environment with this checkout.
The native CPU build must match the machine; the upstream base wheel has x86-64-v3 requirements.
The current CUDA adapter also needs Symmetrix's `backend_loader.select_backend` API.

For the ASE/MACE preset, install the model runtime following MACE's instructions (`mace-torch`).
For torch-sim, follow [TorchSim's installation instructions](https://github.com/TorchSim/torch-sim)
for `torch-sim-atomistic`, a compatible PyTorch/MACE stack, and the desired CPU/CUDA platform.
These calculator packages are not declared as CryoXplorer extras, and their full version combination is not locked.
Do not treat the old archived backend branches or calculator examples as current installation instructions.

Choose CPU first. `--device cpu` explicitly requests Symmetrix CPU; `--device cuda` resolves a matching CUDA plugin
and refuses CPU fallback. The setting overrides the inherited `SYMMETRIX_BACKEND` for relaxation children.
A selected CUDA backend does not prove that its driver and dynamic libraries can execute a model.
The maintained environment exposed a `libcudart.so` loading problem; do not work around it by linking arbitrary CUDA versions.

CPU JIT compilation may need a compatible C++ toolchain and can dominate the first calculation.
The AP wrapper uses a private local `/tmp` JIT cache unless `SYMMETRIX_JIT_CACHE` is set.
An explicit cache must have the required ownership/permissions and support atomic no-replace rename;
not all NFS filesystems do. See [environment troubleshooting](#6-common-environment-problems).

## 5. Validate the installation in layers

```bash
python -m pip check
cryox --version
cryox --help
cryox run --help
cryox match --help
python -m cryoxplorer --help
```

Then check your selected path: AIRSS executables, TCSP local resources, and/or the model runtime.
Importing a package or displaying help is not proof that a model can evaluate energy, forces, and stress.
After dependencies are prepared, run one generation candidate, then one CPU relaxation candidate.
A short optimization may end as `NONCONVERGED`; this differs from `environment_error`.

### Validation status of these instructions

On 2026-11-11, documentation checks exercised the current checkout's help/version commands, parsed the documented
CLI examples, checked shell syntax and local links, and ran no-worker previews plus matching/selection/offline
dataset operations on synthetic temporary fixtures. The maintained environment passed `pip check`.
No fresh environment was created, no external package or large resource was downloaded, and no real generation,
model evaluation, or relaxation was launched for these documentation checks. Earlier local CPU smoke tests do not
establish clean-machine or general CUDA/platform compatibility.

For development tests:

```bash
python -m pip install -e '.[test]'
python -m pytest tests/unit
```

Unit tests use disposable fixtures/fake executables. Real integration tests require explicit opt-in and external resources;
do not enable them simply to check an installation.

## 6. Common environment problems

| Symptom | Check |
|---|---|
| `cryox` not found or imports an old checkout | Activate the intended environment; inspect `command -v cryox` and `python -c 'import cryoxplorer; print(cryoxplorer.__file__)'`; reinstall this checkout if necessary. |
| Missing `ap` / `buildcell` | They are separate dependencies; verify PATH and the AP CLI before running AIRSS. |
| Missing TCSP resources | Pass a custom YAML; verify each resolved file and template directory. Python extras do not provide these files. |
| Missing model | Pass a real local `--model`; never assume the default developer checkpoint is distributed. |
| CUDA selected but `libcudart.so` cannot load | Verify matching driver/runtime/backend packages using upstream instructions; CPU is a separate execution choice. |
| First CPU run appears slow | Inspect `ap.log` for JIT/model initialization; allow suitable candidate timeouts. |
| JIT cache permission or atomic-rename error | Use a private, supported local cache location rather than an unsuitable shared mount. |
| AP returns zero without usable output | Inspect its log; CryoXplorer rejects the absence of optimization evidence/results rather than counting convergence. |

The current AP integration may suppress an optimizer traceback in some AIRSSpy builds. A locally prepared logging patch
is not a required installed dependency or a publicly validated release. Consult the upstream maintainers if logs are incomplete.

## Release readiness

The current checkout has no verified public clone/PyPI address, complete clean-machine environment lock, or declared
root project license. The [TCSP notice](../src/cryoxplorer/generation/tcsp/LICENSE-TCSP.txt) is preserved, but it does not
supply a license declaration for the entire project. Maintainers should resolve these items before presenting this as
an independently reproducible public release. Existing local CPU tests are not a substitute for that validation.

Return to the [homepage](../README.md) or continue with [Usage](usage.md).


## Optional Generator Python environment

Existing generators continue using the installed Core environment. P3 can use an **already prepared** external
Python for a finite-candidate Adapter that declares external support; it never installs packages, creates an
environment or downloads weights. The target need not contain CryoXplorer. See [runtime configuration and
Adapter requirements](../reports/design/generator-runtime.md). MatterGen and CrystalFlow use this bridge for GPU sampling. AIRSS, TCSP and PyXtal use Core for generation.
