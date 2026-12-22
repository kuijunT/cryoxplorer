# Installation

**English** · [简体中文](installation.zh-CN.md) · [User guide](README.md)

| Goal | Install on |
| --- | --- |
| Explore the demo or manage remote jobs | Your computer. Ask the maintainer for a MATCSG 1.0.0 archive and `SHA256SUMS`. [Verify, extract and launch](workbench.md#open-the-offline-client). The archives include the client runtime and web assets. |
| Run the browser client from a checkout | Your computer. [Build the frontend and install the Python client](#run-the-workbench-from-source). |
| Run real calculations from the GUI or CLI | A Linux host. Use the [Core wheel and offline instructions](workbench.md#prepare-linux-for-real-calculations) or [install Core from source](#1-python-environment-and-project). Add the tools, data and weights for your method. |

For local Linux calculations, install both components. Remote operation requires the system OpenSSH client. The demo uses synthetic data and needs only the client.

## Run the workbench from source

Use a checkout of [the private repository](https://github.com/kuijunT/cryoxplorer) or a source archive from the maintainer. Run the following in Bash from the project root on Linux with Python 3.12+, Node.js 24+ and npm. Use a separate client environment. The initial dependency installation needs access to package registries or a prepared mirror.

```bash
python3.12 -m venv "$HOME/.venvs/matcsg-client"
source "$HOME/.venvs/matcsg-client/bin/activate"
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
python -m pip install -e ./client
matcsg-client
```

The build places the web assets in `client/src/matcsg_client/static/`. Rebuild after frontend changes. Choose **EN → Explore demo mode**. Keep the terminal open and press Ctrl+C to exit. With `matcsg-client --no-browser`, open the URL from the terminal on the same computer. Keep that URL private.

## 1. Python environment and project

On the Linux computing host, use a separate terminal in the source root with Python 3.12+ and `taskset` from util-linux. Slurm is optional for direct runs. For the wheel installation, skip this source block.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
matcsg --version
matcsg run --help
command -v taskset
```

**Using an existing environment.** Skip the two environment setup lines above, activate your Python 3.12+ environment and run `python -m pip install -e .` from the repository root. An editable installation loads Python code from this checkout. Reinstall after switching checkouts or changing dependencies or command entry points. Keep environments used by running jobs intact.

```bash
python -c "import sys, matcsg; print(sys.executable); print(matcsg.__file__)"
command -v matcsg
matcsg --version
python -m pip check
```

Check that the interpreter and CLI come from the intended environment, the module points to this checkout’s `src/matcsg/__init__.py`, and the CLI prints `matcsg 1.0.0`. For a local workbench, run `export MATCSG_PROGRAM="$(command -v matcsg)"` while the compute environment is active. Then activate the client environment in the same terminal and run `matcsg-client`.

For the GUI, [configure the workspace and resources](workbench.md#register-resources-on-the-computing-host), then run `matcsg agent --check` in this environment. For local execution, make `matcsg` available to the launcher or set `MATCSG_PROGRAM` to the absolute path of this environment's `matcsg` executable before launching the client.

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
2. Obtain a compatible AIRSSpy build from the maintainer. Make its `ap` executable available on `PATH` in
   the Linux compute environment. Check [AIRSSpy versions and pressure behavior](#airsspy-and-zero-pressure-relaxation)
   before replacing a working installation.

Verify the executable interface without launching a search:

```bash
command -v taskset
command -v buildcell
command -v ap
ap --help
ap run search --help
ap run relax --help
```

MATCSG uses `ap run search` with generation-only or ML options, and `ap run relax` for frozen candidates.
Pure AIRSS generation requires `ap` and `buildcell`, but does not initialize a relaxation model.
An alternate AP launcher can be selected with `--ap-executable ~/matcsg-envs/workbench/bin/ap`.

AIRSS constraints belong in a seed CELL file. A small silicon example is in the
[Quick Start](../README.md#quick-start-one-airss-candidate).
You may pass it directly with `--seed-cell`, or create a custom YAML:

```yaml
# configs/airss.yaml; place si.cell in this same directory
seed_cell: si.cell
```

```bash
matcsg run --generator airss --generator-config configs/airss.yaml \
  --formula Si --generate-only --num-structures 1 \
  --output-dir outputs/airss-custom --run-dir runs/airss-custom
```

A YAML-relative seed path is resolved against the YAML file's directory; `--seed-cell` overrides it.
Do not edit installed package files just to choose a seed.

## 3. TCSP generator

The adapter is based on [upstream TCSP](https://github.com/usccolumbia/TCSP).
MATCSG supplies the adapter code, not the upstream resource collection.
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
python -m pip install -e '.[pyxtal]'
python -c 'from pyxtal import pyxtal; print("PyXtal import OK")'
matcsg run --generator pyxtal --generator-config examples/generators/pyxtal.yaml \
  --formula NaCl --num-structures 3 --run-dir runs/pyxtal-nacl --output-dir outputs/pyxtal-nacl
```

PyXtal requires no weights, GPU or AIRSS executable for pure generation. Its optional dependencies include symmetry
tables and structure-processing libraries. Inspect dependency changes before modifying an existing scientific environment.
The exercised Linux/Python 3.12.9 environment needed six new packages and no existing-package upgrades; this is not a
claim that every clean environment has been tested. Generation and real AP/Symmetrix relaxation were tested separately.
See [usage and count semantics](usage.md#pyxtal).

## MatterGen and CrystalFlow

Use a separate Python/Torch environment for each generator. [Save one profile](workbench.md#share-one-profile-across-models) per generator using the [environment and project folder](generator-installation.md). Rescan after adding checkpoints. Keep their Torch stacks separate from Core. See the [reference environments](maintenance/model-environments.md) for checkpoint hashes, uv commands, CUDA and PyG wheels, and GPU validation results.

Pinned upstream sources are MatterGen `92423660a8bd70e83679086e88f88596d484dc16` (Python 3.10,
Torch 2.2.1/cu121) and CrystalFlow `9c25ff0245d787efd87c9d1d797a8968443608cc` (Python 3.11,
Torch 2.3.1/cu121). Check official project licenses and model terms; weights are not bundled or redistributed here.
After installing the upstream environments with uv, run from this checkout:

```bash
# Set MG_PYTHON and CF_PYTHON to the two independent env/bin/python paths.
uv pip install --python "$MG_PYTHON" --no-deps ./external/generators
uv pip install --python "$CF_PYTHON" --no-deps ./external/generators
"$MG_PYTHON" -I -c 'import matcsg_mattergen'
"$CF_PYTHON" -I -c 'import matcsg_crystalflow'
# Choose new inventory filenames; existing inventories are never overwritten.
"$MG_PYTHON" external/generators/record_environment.py ~/matcsg-envs/mattergen/inventory.json
"$CF_PYTHON" external/generators/record_environment.py ~/matcsg-envs/crystalflow/inventory.json
```

The adapter installs no third-party dependencies. Each inventory records the dependencies used for inference.
Core checks the installed adapter against `external/generators` in a checkout or `share/matcsg/generators`
in a Core wheel installation. For the release wheels, follow the [adapter and profile instructions](workbench.md#optional-mattergen-and-crystalflow-integration).
Recheck the installation after changing the adapter or its dependencies. Compute nodes need access to the
upstream sources, weights and inventories, and a compatible GPU allocation.

## 4. Relaxation backends and model files

All Workflow relaxation requires AIRSSpy's `ap` ML interface and a separately prepared calculator environment.
Runs default to generation only. Select relaxation explicitly with `--backend symmetrix` (or another supported
backend). Relaxation defaults are CPU, FIRE, `fmax=0.1 eV/angstrom`, 200 steps, and `pressure=0.001 GPa`.
A model or other relaxation-only argument without `--backend` is an error; it does not enable relaxation.

### AIRSSpy and zero-pressure relaxation

**Upgrading AIRSSpy will not enable full cell relaxation at zero external pressure in the Symmetrix path checked on 2026-12-20.**
Both 0.1.4 builds below optimize atomic positions with a fixed cell at `0 GPa`.
The MATCSG default, `0.001 GPa` (1 MPa), allows both cell shape and volume to change under a small positive pressure.
For an exact zero-pressure target, use a method with independent control of cell degrees of freedom and check the stress and lattice trajectory.

| AIRSSpy source | Implications for MATCSG |
|---|---|
| [PyPI 0.1.3](https://pypi.org/project/airsspy/0.1.3/) | Latest published release at the time of the check. Its wheel lacks the `ap` console entry point and the ML relaxation module. Installing from PyPI alone cannot supply the required interface. |
| [Upstream develop at a5bacd9, version 0.1.4](https://github.com/zhubonan/airsspy/blob/a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90/src/airsspy/jf/ml_runners.py#L512-L521) | Symmetrix and ASE/MACE share the ASE runner. It enables the cell filter only at positive pressure. |
| Locally patched 0.1.4 | Same pressure behavior, different source. Keep the working environment available for queued and running jobs. |

Use one release for the workbench, Linux core and optional generator adapters. The CPU measurements below describe a historical reference environment.
The versions below describe the Linux CPU comparison. They do not specify a complete installation lock.

| Component | Observed versions |
|---|---|
| Compute environment | Python 3.12.9, ASE 3.26.0, NumPy 2.4.4 |
| Symmetrix and MACE-128-L1 | `symmetrix-xl 0.1.1`, `mace-torch 0.3.15`, PyTorch 2.9.1 (local build `2.9.1+cu128` on CPU) |
| Optional torch_sim | `torch-sim-atomistic 0.6.1` was present. Its separate cell handling was outside this test. |

The `symmetrix-xl` distribution exposes the `symmetrix` Python module. Check the imported module path before installing
another distribution with that name. The [upstream 0.1.4 mace and symmetrix extras](https://github.com/zhubonan/airsspy/blob/a5bacd9a3c7089a8fb44b8d2fa96dc70bbb13a90/pyproject.toml#L56-L68)
require `mace-torch>=0.3.16` on Python 3.12+ and may replace the tested 0.3.15.

Run these read-only checks in the Linux environment used for computation, including on SSH or Slurm hosts.
For generation only, stop after the help commands. Run the Python block in a Symmetrix environment
with the interpreter used by `ap`, including when you set a custom `--ap-executable`.

```bash
command -v matcsg
matcsg --version
command -v ap
ap run search --help
ap run relax --help
python - <<'PY'
import hashlib
import sys
from importlib.metadata import version
from pathlib import Path

import symmetrix
from airsspy.jf import ml_runners

print("Python", sys.version.split()[0], sys.executable)
for name in ("airsspy", "ase", "symmetrix-xl", "mace-torch", "torch", "numpy"):
    print(name, version(name))
print("symmetrix", symmetrix.__version__, symmetrix.__file__)
runner = Path(ml_runners.__file__)
print(runner, hashlib.sha256(runner.read_bytes()).hexdigest())
PY
```

Compare the `ml_runners.py` digest with the [recorded builds and measurements (中文)](validation/workbench.zh-CN.md#零外压与晶胞自由度).
Test a future candidate build in a separate environment. Replay the same strained input and check the cell matrix and
residual stress. A `CONVERGED` result alone cannot establish which degrees of freedom were optimized.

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

| `--backend` | Calculator passed to AP | Device support in MATCSG |
|---|---|---|
| `symmetrix` | `ase:symmetrix:<local-model>` | `cpu`, `cuda`; no `cuda:N` |
| `ase` | MACE ASE calculator by default | `cpu` |
| `torch_sim` | `torch-sim:mace:<local-model>` | `cpu`, `cuda`, `cuda:N` |

For CPU Symmetrix, consult the [Symmetrix-XL upstream guide](https://github.com/bonan-group/symmetrix-xl)
and check the [versions used for the comparison](#airsspy-and-zero-pressure-relaxation).

This external installation has not been validated from a clean environment with this checkout.
The native CPU build must match the machine; the upstream base wheel has x86-64-v3 requirements.
The current CUDA adapter also needs Symmetrix's `backend_loader.select_backend` API.

For the ASE/MACE preset, install the model runtime following MACE's instructions (`mace-torch`).
For torch-sim, follow [TorchSim's installation instructions](https://github.com/TorchSim/torch-sim)
for `torch-sim-atomistic`, a compatible PyTorch/MACE stack, and the desired CPU/CUDA platform.
These calculator packages are not declared as MATCSG extras, and their full version combination is not locked.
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
matcsg --version
matcsg --help
matcsg run --help
matcsg match --help
python -m matcsg --help
```

Then check your selected path: AIRSS executables, TCSP local resources, and/or the model runtime.
Importing a package or displaying help is not proof that a model can evaluate energy, forces, and stress.
After dependencies are prepared, run one generation candidate, then one CPU relaxation candidate.
A short optimization may end as `NONCONVERGED`; this differs from `environment_error`.

### Validation status of these instructions

See [historical generator validation (中文)](validation/generator.zh-CN.md) and the [workbench validation history (中文)](validation/workbench.zh-CN.md) for coverage and limitations.
The [2026-12-20 CPU comparison](validation/workbench.zh-CN.md#零外压与晶胞自由度) records separate checks for the compute environment and the additional client dependencies.

On 2026-11-11, documentation checks exercised the then-current CLI's help/version commands, parsed the documented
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
| `matcsg` not found or imports an old checkout | Activate the intended environment; inspect `command -v matcsg` and `python -c 'import matcsg; print(matcsg.__file__)'`; reinstall this checkout if necessary. |
| Missing `ap` / `buildcell` | They are separate dependencies; verify PATH and the AP CLI before running AIRSS. |
| Missing TCSP resources | Pass a custom YAML; verify each resolved file and template directory. Python extras do not provide these files. |
| Missing model | Pass a real local `--model`; never assume the default developer checkpoint is distributed. |
| CUDA selected but `libcudart.so` cannot load | Verify matching driver/runtime/backend packages using upstream instructions; CPU is a separate execution choice. |
| First CPU run appears slow | Inspect `ap.log` for JIT/model initialization; allow suitable candidate timeouts. |
| JIT cache permission or atomic-rename error | Use a private, supported local cache location rather than an unsuitable shared mount. |
| AP returns zero without usable output | Inspect its log; MATCSG rejects the absence of optimization evidence/results rather than counting convergence. |

The current AP integration may suppress an optimizer traceback in some AIRSSpy builds. A locally prepared logging patch
is not a required installed dependency or a publicly validated release. Consult the upstream maintainers if logs are incomplete.

## Optional Generator Python environment

Existing generators continue using the installed Core environment. P3 can use an **already prepared** external
Python for a finite-candidate Adapter that declares external support; it never installs packages, creates an
environment or downloads weights. The target need not contain MATCSG. See [runtime configuration and
Adapter requirements](design/generator-runtime.md). MatterGen and CrystalFlow use this bridge for GPU sampling. AIRSS, TCSP and PyXtal use Core for generation.

## Distribution

These instructions cover the private release and source checkout. They assume no public PyPI release.
The project has no complete clean-machine environment lock or declared root license.
The [TCSP notice](../src/matcsg/generation/tcsp/LICENSE-TCSP.txt) covers the adapted TCSP code only.
Check the [validation record (中文)](validation/workbench.zh-CN.md) for tested configurations before deploying to a new host.

Return to the [homepage](../README.md) or continue with the [CLI guide](usage.md).
