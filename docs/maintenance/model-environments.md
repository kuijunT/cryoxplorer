# MatterGen and CrystalFlow reference environments

The Linux GPU tests in November 2026 used uv 0.8.3 and a separate Python environment for each generator.
The commands reproduce the selected upstream versions and wheel targets. Transitive dependencies can change.
Check upstream licences before downloading weights.

| Project | Source commit | Python | PyTorch |
|---|---|---|---|
| [MatterGen](https://github.com/microsoft/mattergen) | `92423660a8bd70e83679086e88f88596d484dc16` | 3.10.18 | 2.2.1+cu121 |
| [CrystalFlow](https://github.com/ixsluo/CrystalFlow) | `9c25ff0245d787efd87c9d1d797a8968443608cc` | 3.11.13 | 2.3.1+cu121 |

## Checkpoints

To [set up a shared profile](../generator-installation.md), select the Python environment and the project folder, for example `~/packages/mattergen` or `~/packages/crystalflow`. The workbench checks `checkpoints/` for MatterGen and `ckpt-v1.0.0/` for CrystalFlow. Existing installations under `model/` can stay in place.

For MatterGen, verify `<model>/checkpoints/last.ckpt` inside the model root against the Git LFS digest. A source checkout may contain only a pointer to this file. Follow the [official Git LFS instructions](https://github.com/microsoft/mattergen#get-started-with-a-pre-trained-model) or use the [official model files](https://huggingface.co/microsoft/mattergen/tree/main/checkpoints).
For CrystalFlow, the [release archive](https://github.com/ixsluo/CrystalFlow/releases/tag/v1.0.0-alpha.1)
`ckpt-v1.0.0.zip` had SHA-256 `e0fa32e383d46f8d051859d90e3a11313970cabca2b0688ac9d4ed6e0156d728`.
Keep the selected model directory with `hparams.yaml`, `lattice_scaler.pt`, `prop_scalers.pt` and `prop_scaler.pt`.
Check each archive member after extraction. Core verifies the weights and the companion configuration and scaler digests in [the pinned manifest](../../src/cryoxplorer/generation/models.py). See [generation controls](../generation-controls.md) for task examples and supported condition tuples.

| Model | File | SHA-256 |
|---|---|---|
| `mattergen_base` | `last.ckpt` | `81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef` |
| `mp_20_base` | `last.ckpt` | `ffb80e4425a6f99f479a67b8cd111885d45117234e8947ff77eb3a55df420b9a` |
| `chemical_system` | `last.ckpt` | `4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e` |
| `space_group` | `last.ckpt` | `1b6ab06739f4319d75f4a19960840ec3c8d3d32ee842c996876ef9d8b188e4bb` |
| `dft_band_gap` | `last.ckpt` | `864ebbfd360e0a8287287d290a552da6b6bd92d67418a6a40be419ed3acd5e7e` |
| `dft_mag_density` | `last.ckpt` | `01dd3e86805165412e0810e2a77a4756f8e1020f3ff2707c74af0a3f88a1bb8e` |
| `ml_bulk_modulus` | `last.ckpt` | `67f7f5e28695776ed285a293b30160f8b546063cbac4a763a36f6ca3f6242db6` |
| `chemical_system_energy_above_hull` | `last.ckpt` | `50d4a51b109b178db98de82849d0ad14397b663526b2387caee3a643f27e326a` |
| `dft_mag_density_hhi_score` | `last.ckpt` | `98a4f2f9263b013d7d94a04c08e6928f90933d5f02c75f9b58c12609dddef016` |
| `CSP-mp-20` | `epoch=2462-step=261078.ckpt` | `b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2` |
| `DNG-mp-20` | `epoch=2694-step=72765.ckpt` | `abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780` |
| `CSP-mp-calypso-60` | `epoch=1714-step=3524325.ckpt` | `6371dd8a0e9dbd5d668635a37af26f0660b2375f58b309ee536e8a188776d54b` |
| `DNG-mp-20-Ef` | `epoch=2219-step=59940.ckpt` | `d43fa17b43adeb42a81719b2d3c7463a59f0107044269a5fbfad5c2be7d881a4` |

## Linux x86-64 installation

Set `MG_SRC` and `CF_SRC` to absolute paths to the pinned source checkouts. Run in a new directory
for the two environments. The wheel URLs below target CPython 3.11 and CUDA 12.1 for CrystalFlow.

```bash
uv venv --python 3.10 .mattergen
uv venv --python 3.11 .crystalflow
MG_PYTHON="$PWD/.mattergen/bin/python"
CF_PYTHON="$PWD/.crystalflow/bin/python"
(cd "$MG_SRC" && uv pip install --default-index https://pypi.org/simple --python "$MG_PYTHON" -e "$MG_SRC")
cat > crystalflow-constraints.txt <<'CONSTRAINTS'
torch==2.3.1
torchvision==0.18.1
torchaudio==2.3.1
lightning==2.3.2
torch-geometric==2.5.3
numpy<2
CONSTRAINTS
UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=2 uv pip install \
  --default-index https://pypi.org/simple --python "$CF_PYTHON" \
  'torch @ https://download.pytorch.org/whl/cu121/torch-2.3.1%2Bcu121-cp311-cp311-linux_x86_64.whl' \
  'torchvision @ https://download.pytorch.org/whl/cu121/torchvision-0.18.1%2Bcu121-cp311-cp311-linux_x86_64.whl' \
  'torchaudio @ https://download.pytorch.org/whl/cu121/torchaudio-2.3.1%2Bcu121-cp311-cp311-linux_x86_64.whl' 'numpy<2'
UV_HTTP_TIMEOUT=120 uv pip install --default-index https://pypi.org/simple \
  --python "$CF_PYTHON" torch_geometric==2.5.3 \
  'pyg_lib @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/pyg_lib-0.4.0%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_cluster @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_cluster-1.6.3%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_scatter @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_scatter-2.1.2%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_sparse @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_sparse-0.6.18%2Bpt23cu121-cp311-cp311-linux_x86_64.whl' \
  'torch_spline_conv @ https://data.pyg.org/whl/torch-2.3.0%2Bcu121/torch_spline_conv-1.2.2%2Bpt23cu121-cp311-cp311-linux_x86_64.whl'
UV_HTTP_TIMEOUT=120 UV_CONCURRENT_DOWNLOADS=4 uv pip install --default-index https://pypi.org/simple \
  --python "$CF_PYTHON" \
  -c crystalflow-constraints.txt \
  lightning==2.3.2 finetuning_scheduler hydra-core omegaconf python-dotenv wandb swanlab rich \
  p_tqdm pymatgen pyxtal smact matminer einops chemparse torchdyn 'setuptools<81'
uv pip install --python "$CF_PYTHON" -e "$CF_SRC"
uv pip check --python "$MG_PYTHON"
uv pip check --python "$CF_PYTHON"
```

Continue with the [adapter installation and environment inventory](../installation.md#mattergen-and-crystalflow).

## Validation limits

The [December checks](../validation/generator.zh-CN.md) include 13 official checkpoints, native target inputs and frozen recovery. Generated properties remain unevaluated.

On 2026-11-19 the native GPU checks generated two structures per mode. The CLI generated three per mode
with a sampling batch size of two. All four runs resumed without resampling. The chemical-system run
preserved Li and O while varying the atom counts. CSP preserved all eight atoms of Na4Cl4.
AP/Symmetrix CPU relaxation converged for three chemical-system and three CSP candidates.
Unconditional relaxation was untested. Identical seeds across separate GPU runs did not guarantee
identical initial structures. Use frozen candidates for replay.
