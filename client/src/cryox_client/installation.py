"""Generate copy-only Linux Bash recipes without connecting to, or changing, a machine."""

from __future__ import annotations

import shlex
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from cryox_client.api.models import InstallPlan

EXTERNAL = {
    "mattergen": ("3.10", "microsoft/mattergen", "92423660a8bd70e83679086e88f88596d484dc16"),
    "crystalflow": ("3.11", "ixsluo/CrystalFlow", "9c25ff0245d787efd87c9d1d797a8968443608cc"),
}


def _path(path: str) -> str:
    """Quote one literal Linux pathname, expanding only the leading ~/."""
    if (
        not path.isprintable()
        or not path.startswith(("/", "~/"))
        or ".." in PurePosixPath(path).parts
        or len(PurePosixPath(path).parts) < 2
    ):
        raise ValueError("Enter a Linux absolute path or ~/path without traversal or control characters")
    return '"$HOME"/' + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)


# Digests from the source pins and release metadata recorded in
# docs/maintenance/model-environments.md. A blank host cannot import Core.
MATTERGEN = {
    "mattergen_base": "81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef",
    "mp_20_base": "ffb80e4425a6f99f479a67b8cd111885d45117234e8947ff77eb3a55df420b9a",
    "chemical_system": "4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e",
    "space_group": "1b6ab06739f4319d75f4a19960840ec3c8d3d32ee842c996876ef9d8b188e4bb",
    "dft_band_gap": "864ebbfd360e0a8287287d290a552da6b6bd92d67418a6a40be419ed3acd5e7e",
    "dft_mag_density": "01dd3e86805165412e0810e2a77a4756f8e1020f3ff2707c74af0a3f88a1bb8e",
    "ml_bulk_modulus": "67f7f5e28695776ed285a293b30160f8b546063cbac4a763a36f6ca3f6242db6",
    "chemical_system_energy_above_hull": "50d4a51b109b178db98de82849d0ad14397b663526b2387caee3a643f27e326a",
    "dft_mag_density_hhi_score": "98a4f2f9263b013d7d94a04c08e6928f90933d5f02c75f9b58c12609dddef016",
}
MATTERGEN_CONFIG = {
    "mattergen_base": "08a847bc4728574e75accc8185587201b27aa30d79526e5a560d34348c62e74e",
    "mp_20_base": "2dcedde3dd4b379b4edc995a046bdc3e859ec2bc07bf83d35c09d6cb90b0197e",
    "chemical_system": "518a07b6c659ef746fcd9a72884909365b6ad52683d99b1a037883a3e9f2ce96",
    "space_group": "239eac4d8a912667cf95ca4755033b06d47a3952acc008560da43c91819e6108",
    "dft_band_gap": "67bd422aeb419fb9a13176c141ec418fe4bb75020d019b17a7c32186acb932d5",
    "dft_mag_density": "8f6b44d0775229e689148b86fbe08b1f82991c59af8bf1606a775168d54bce28",
    "ml_bulk_modulus": "51f100d2fbbf609bb197598477f6324adcc9b942efbd91eb056dcb4335762c67",
    "chemical_system_energy_above_hull": "ac00a6a5e988a5ce9ea911a4bd9ea74870ce01eb905bc72c16f3d3e113566d24",
    "dft_mag_density_hhi_score": "86b06dab5e502a5d45067ea86c08d97c8c39a2cb0515f52d6c82dbd0501ea53d",
}
CRYSTALFLOW_URL = "https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip"
CRYSTALFLOW_FILES = {
    "CSP-mp-20/epoch=2462-step=261078.ckpt": "b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2",
    "CSP-mp-20/hparams.yaml": "1be9aa0c4d1bde9caf5ed8d76f4ff3760c667ba2bfa29d6c5d6bba01c3bc0a1b",
    "CSP-mp-20/lattice_scaler.pt": "baad2a8f6e8086a47c612e7a16cd0f10ea987c5fdd6309eda52cfa51a0f9d289",
    "CSP-mp-20/prop_scaler.pt": "7f2725921427bd0d996199756ba5ff01be6cb5aeb60f8fb143f037a31f88f7ee",
    "CSP-mp-20/prop_scalers.pt": "a10252190bc3b47559a63fb581054049e41827a14ce83cfcd8ff83b4c2b2963b",
    "CSP-mp-calypso-60/epoch=1714-step=3524325.ckpt": "6371dd8a0e9dbd5d668635a37af26f0660b2375f58b309ee536e8a188776d54b",
    "CSP-mp-calypso-60/hparams.yaml": "cbba1e023de2d642620357cc14696e7dcab7893f5e3b7ae63b4ed5e9cbcaf553",
    "CSP-mp-calypso-60/lattice_scaler.pt": "d40e443ce99b2b23b3a3e504270820b588724f2cc6b099d3f03f6f65802a7c5e",
    "CSP-mp-calypso-60/prop_scaler.pt": "c56a59eb026d413752f6b3e687d8ca3f1fb61a21123c5528bb57b6fb20336de6",
    "CSP-mp-calypso-60/prop_scalers.pt": "2e96f5e1a2fe83b706a98e731bac9532e23a02513af8e89ec3365dabf491e600",
    "DNG-mp-20-Ef/epoch=2219-step=59940.ckpt": "d43fa17b43adeb42a81719b2d3c7463a59f0107044269a5fbfad5c2be7d881a4",
    "DNG-mp-20-Ef/hparams.yaml": "c3ec1eb9bf863b4806a6dd74c4962794ca4d44dc06a50c4eeae94c434beaaebd",
    "DNG-mp-20-Ef/lattice_scaler.pt": "585fdb74070038c00b985081a0d0f340886a5427493bfc9662caa88ebca14b6a",
    "DNG-mp-20-Ef/prop_scaler.pt": "305198065ea0f36fa0182158f15152a75c2fdfe4c170aa3a0ab5e5a9f7a29e06",
    "DNG-mp-20-Ef/prop_scalers.pt": "da30db08407fd5fc68858c2bf5100bafeb96500d24bbf23d42fd26097dba596e",
    "DNG-mp-20/epoch=2694-step=72765.ckpt": "abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780",
    "DNG-mp-20/hparams.yaml": "a289445d6848f51d28dd394cbcc05f100c37327b67ffdeb5060931a7bccd9135",
    "DNG-mp-20/lattice_scaler.pt": "baad2a8f6e8086a47c612e7a16cd0f10ea987c5fdd6309eda52cfa51a0f9d289",
    "DNG-mp-20/prop_scaler.pt": "7f2725921427bd0d996199756ba5ff01be6cb5aeb60f8fb143f037a31f88f7ee",
    "DNG-mp-20/prop_scalers.pt": "a10252190bc3b47559a63fb581054049e41827a14ce83cfcd8ff83b4c2b2963b",
}
CRYSTALFLOW_ZIP = "e0fa32e383d46f8d051859d90e3a11313970cabca2b0688ac9d4ed6e0156d728"


def _project(data, name):
    if name in data.projects:
        return data.projects[name].rstrip("/")
    _path(data.sources)
    return f"{data.sources.rstrip('/')}/{name}"


def _model_root(data, name):
    if "weights" in data.model_fields_set and not data.model_roots and "purpose" not in data.model_fields_set:
        return data.weights if name == "mattergen" else f"{data.weights}/ckpt-v1.0.0"
    folder = "checkpoints" if name == "mattergen" else "ckpt-v1.0.0"
    return data.model_roots.get(name, f"{_project(data, name).rstrip('/')}/{folder}")


def _selected_models(kind, selected, available):
    if selected is None:
        return list(available)
    if not selected or set(selected) - set(available):
        raise ValueError(f"Select at least one supported {kind} model")
    return list(dict.fromkeys(selected))


def _locations(data, kind, models):
    """Quote each path once. All keys in shell control flow come from the pinned manifest."""
    folder = "checkpoints" if kind == "mattergen" else "ckpt-v1.0.0"
    lines = [
        f"project={_path(_project(data, kind))}",
        f"root={_path(_model_root(data, kind))}",
        f'official="$project/{folder}"',
        "declare -A saved=()",
    ]
    for model in models:
        if model in data.model_dirs:
            directory = data.model_dirs[model]
            if PurePosixPath(directory).name != model:
                raise ValueError("Invalid existing model folder")
            lines.append(f"saved[{model}]={_path(directory)}")
    lines.extend(
        [
            'matches() { test -f "$1" && test ! -L "$1" && test "$(sha256sum < "$1" | cut -d " " -f1)" = "$2"; }',
            'fail() { echo "$*" >&2; exit 1; }',
        ]
    )
    return lines


def _mattergen_weights(data):
    """Use only complete, verified model pairs. Replace an exact Git pointer only after verification."""
    models = _selected_models("MatterGen", data.mattergen_models, MATTERGEN)
    _, repo, commit = EXTERNAL["mattergen"]
    lines = _locations(data, "mattergen", models)
    lines.extend(
        [
            "declare -A weights=() configs=()",
            *(f"weights[{model}]={MATTERGEN[model]} configs[{model}]={MATTERGEN_CONFIG[model]}" for model in models),
            f"for model in {' '.join(models)}; do",
            '  weight_hash="${weights[$model]}" config_hash="${configs[$model]}"',
            '  folder="$root/$model"',
            '  weight="$folder/checkpoints/last.ckpt"',
            '  for dir in "$folder" "${saved[$model]}" "$official/$model" "$project/model/$model"; do',
            '    if test -n "$dir" && matches "$dir/config.yaml" "$config_hash" && matches "$dir/checkpoints/last.ckpt" "$weight_hash"; then',
            '      echo "Verified $dir"',
            "      continue 2",
            "    fi",
            "  done",
        ]
    )
    if data.offline or data.verify_only:
        lines.append(
            '  fail "Missing or invalid $model: check config.yaml and checkpoints/last.ckpt in the same directory."'
        )
    else:
        lines.extend(
            [
                '  test ! -L "$root" && test ! -L "$weight" && test ! -L "$folder" && test ! -L "$folder/checkpoints" || fail "Symbolic link: $folder"',
                '  rel="checkpoints/$model/checkpoints/last.ckpt"',
                f'  test "$(git -C "$project" rev-parse HEAD)" = {commit} || fail "Incompatible project revision"',
                '  if ! matches "$folder/config.yaml" "$config_hash"; then',
                '    test ! -e "$folder/config.yaml" && test ! -L "$folder/config.yaml" || fail "Invalid config.yaml preserved: $model"',
                '    mkdir -p "$folder"',
                '    tmp=$(mktemp "$folder/.config.XXXXXXXX")',
                """    trap 'rm -f -- "$tmp"' EXIT""",
                '    git -C "$project" show "HEAD:checkpoints/$model/config.yaml" > "$tmp"',
                '    matches "$tmp" "$config_hash" || fail "Invalid config.yaml: $model"',
                '    ln -T "$tmp" "$folder/config.yaml"',
                '    rm -f -- "$tmp"',
                "    trap - EXIT",
                "  fi",
                '  matches "$weight" "$weight_hash" && continue',
                "  pointer() {",
                '    test -f "$weight" && test ! -L "$weight" && test "$(stat -c %s "$weight")" -lt 1024 &&',
                '    grep -Fxq "oid sha256:$weight_hash" "$weight" && git -C "$project" show "HEAD:$rel" | cmp -s - "$weight"',
                "  }",
                '  if test -e "$weight" && ! pointer; then fail "Invalid file preserved: $weight"; fi',
            ]
        )
        if data.mattergen_download == "lfs":
            lines.extend(
                [
                    '  if test "$root" = "$official" && git lfs version >/dev/null 2>&1; then',
                    '    git -C "$project" lfs pull --include="$rel" --exclude=""',
                    '    matches "$weight" "$weight_hash" || fail "Git LFS verification failed: $weight"',
                    '    echo "Verified $model"',
                    "    continue",
                    "  fi",
                ]
            )
        lines.extend(
            [
                '  mkdir -p "$folder/checkpoints"',
                '  tmp=$(mktemp "$weight.XXXXXXXX")',
                """  trap 'rm -f -- "$tmp"' EXIT""",
                f'  curl --fail --location --retry 2 "https://media.githubusercontent.com/media/{repo}/{commit}/$rel" -o "$tmp"',
                '  matches "$tmp" "$weight_hash" || fail "Checkpoint SHA-256 mismatch: $model"',
                '  if test -e "$weight"; then',
                '    pointer || fail "Existing file preserved: $weight"',
                '    mv -T -- "$tmp" "$weight"',
                "  else",
                '    ln -T "$tmp" "$weight"',
                '    rm -f -- "$tmp"',
                "  fi",
                "  trap - EXIT",
                '  echo "Verified $model"',
            ]
        )
    lines.append("done")
    return lines


def _flow_weights(data):
    """Check each whole directory first. Extract only missing, allowlisted, verified members."""
    models = _selected_models(
        "CrystalFlow", data.crystalflow_models, sorted({p.split("/")[0] for p in CRYSTALFLOW_FILES})
    )
    source = _locations(data, "crystalflow", models)
    source.extend(
        [
            "declare -A hashes=()",
            *(f"hashes[{p}]={sha}" for p, sha in CRYSTALFLOW_FILES.items() if p.split("/")[0] in models),
            "shopt -s nullglob",
            "locate() {",
            '  file="$1"',
            '  if [[ "$file" == *.ckpt ]]; then',
            '    local files=("${file%/*}"/*.ckpt)',
            '    test "${#files[@]}" -le 1 || return 1',
            '    if test "${#files[@]}" = 1; then file="${files[0]}"; fi',
            "  fi",
            "}",
            "complete() {",
            "  local item file",
            '  test -n "$1" && test -d "$1" || return 1',
            '  for item in "${!hashes[@]}"; do',
            '    [[ "$item" == "$model/"* ]] || continue',
            '    locate "$1/${item#*/}" && matches "$file" "${hashes[$item]}" || return 1',
            "  done",
            "  return 0",
            "}",
            "missing=()",
            f"for model in {' '.join(models)}; do",
            '  for dir in "$root/$model" "${saved[$model]}" "$official/$model" "$project/model/$model"; do',
            '    if complete "$dir"; then echo "Verified $dir"; continue 2; fi',
            "  done",
            '  missing+=("$model")',
            "done",
        ]
    )
    if not data.verify_only:
        lines = [
            *source,
            'if test "${#missing[@]}" -gt 0; then',
            '  archive="$project/ckpt-v1.0.0.zip"',
            '  if test -f "$root/ckpt-v1.0.0.zip"; then archive="$root/ckpt-v1.0.0.zip"; fi',
            '  if test -f "${root%/*}/ckpt-v1.0.0.zip" && test ! -f "$archive"; then archive="${root%/*}/ckpt-v1.0.0.zip"; fi',
            "  tmp= downloaded=",
            """  trap 'if test -n "$tmp"; then rm -f -- "$tmp"; fi; if test -n "$downloaded"; then rm -f -- "$downloaded"; fi' EXIT""",
            '  for model in "${missing[@]}"; do',
            '    test ! -L "$root" && test ! -L "$root/$model" || fail "Symbolic link: $model"',
            '    for item in "${!hashes[@]}"; do',
            '      [[ "$item" == "$model/"* ]] || continue',
            '      locate "$root/$item" || fail "Multiple checkpoint files preserved: $model"',
            '      if test -e "$file" || test -L "$file"; then matches "$file" "${hashes[$item]}" || fail "Invalid file preserved: $file"; fi',
            "    done",
            "  done",
        ]
        if not data.offline:
            lines.extend(
                [
                    '  if test ! -e "$archive"; then',
                    '    mkdir -p "$root"',
                    '    downloaded=$(mktemp "$root/.weights.XXXXXXXX")',
                    '    archive="$downloaded"',
                    f'    curl --fail --location --retry 2 {CRYSTALFLOW_URL} -o "$archive"',
                    "  fi",
                ]
            )
        lines.extend(
            [
                f'  matches "$archive" {CRYSTALFLOW_ZIP} || fail "Missing or invalid archive: $archive"',
                '  for model in "${missing[@]}"; do',
                '    mkdir -p "$root/$model"',
                '    for item in "${!hashes[@]}"; do',
                '      [[ "$item" == "$model/"* ]] || continue',
                '      locate "$root/$item" || fail "Multiple checkpoint files preserved: $model"',
                '      test ! -e "$file" || continue',
                '      tmp=$(mktemp "$file.XXXXXXXX")',
                '      unzip -p "$archive" "ckpt-v1.0.0/$item" > "$tmp"',
                '      matches "$tmp" "${hashes[$item]}" || fail "SHA-256 mismatch: $item"',
                '      ln -T "$tmp" "$file"',
                '      rm -f -- "$tmp"',
                "      tmp=",
                "    done",
                "  done",
                "fi",
            ]
        )
        yield "flow_archive", lines
    yield "flow_weights", [*source, 'test "${#missing[@]}" = 0 || fail "Missing or invalid: ${missing[*]}"']


def _weights(name, data):
    if name == "mattergen":
        yield "mattergen_weights", _mattergen_weights(data)
    else:
        yield from _flow_weights(data)


def _crystalflow_wheels(offline):
    """Use the exact Linux x86_64 CPython 3.11 CUDA builds in the preparation record."""
    torch = {"torch": "2.3.1", "torchvision": "0.18.1", "torchaudio": "2.3.1"}
    pyg = {
        "pyg_lib": "0.4.0",
        "torch_scatter": "2.1.2",
        "torch_cluster": "1.6.3",
        "torch_sparse": "0.6.18",
        "torch_spline_conv": "1.2.2",
    }
    torch_root = "https://download.pytorch.org/whl/cu121"
    pyg_root = "https://data.pyg.org/whl/torch-2.3.0%2Bcu121"
    for packages, tag, root in ((torch, "cu121", torch_root), (pyg, "pt23cu121", pyg_root)):
        for package, version in packages.items():
            if offline:
                yield f"{package}=={version}+{tag}"
            else:
                yield f"'{package} @ {root}/{package}-{version}%2B{tag}-cp311-cp311-linux_x86_64.whl'"


def _external(name, data, wheels):
    """Keep shell control flow intact and give each operation a fresh Bash subshell."""
    version, repo, commit = EXTERNAL[name]
    directory = _path(getattr(data, name))
    python = directory + "/bin/python"
    args = f"--python {python}" + (
        f" --offline {wheels}" if data.offline else " --default-index https://pypi.org/simple"
    )
    if data.purpose == "adapter":
        yield "adapter", _adapter(name, data, args, python)
        return
    src = _path(_project(data, name))
    steps = []
    if not data.offline:
        steps.append(f'mkdir -p "$(dirname -- {src})"')
        steps.append(
            f"test -d {src}/.git || (GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/{repo}.git {src} && GIT_LFS_SKIP_SMUDGE=1 git -C {src} checkout --detach {commit})"
        )
    steps.append(f'test -d {src}/.git && test "$(git -C {src} rev-parse HEAD)" = {commit} || exit 1')
    yield "source", steps
    if data.purpose == "source":
        return
    steps = []
    if name not in data.reuse:
        offline = "--offline " if data.offline else ""
        steps.append(f"test ! -e {directory} && uv venv {offline}--python {version} {directory} || exit 1")
    steps.extend([f"version=$({python} -V)", 'echo "$version"'])
    if name == "mattergen" and name in data.reuse:
        # The adapter accepts Python >=3.10. Only newly created environments pin 3.10.
        steps.extend([r'[[ "$version" =~ ^Python\ 3\.([0-9]+)\. ]]', "(( BASH_REMATCH[1] >= 10 ))"])
    else:
        steps.append(f'[[ "$version" == "Python {version}."* ]]')
    yield "environment", steps
    steps = []
    if name == "crystalflow":
        steps.extend(
            [
                "test $(uname -m) = x86_64",
                f"uv pip install {args} {' '.join(_crystalflow_wheels(data.offline))} torch-geometric==2.5.3 'numpy<2'",
                f"uv pip install {args} torch==2.3.1+cu121 'numpy<2' lightning==2.3.2 finetuning_scheduler==2.3.3 hydra-core omegaconf python-dotenv wandb swanlab rich p_tqdm pymatgen pyxtal smact matminer einops chemparse torchdyn 'setuptools<81'",
            ]
        )
        yield "flow_dependencies", steps
    yield "dependencies", [f"(cd {src} && uv pip install {args} -e .)"]
    yield "adapter", _adapter(name, data, args, python)


def _adapter(name, data, args, python):
    reinstall = "--reinstall-package cryoxplorer-generators " if data.purpose == "adapter" else ""
    return [
        f"uv pip install {args} --no-deps {reinstall}{_path(data.adapter)}",
        f"""{python} -I -c 'import importlib.util as u, sys; sys.exit(u.find_spec("cryox_{name}") is None)'""",
    ]


def _inventory(name, data):
    directory = _path(getattr(data, name))
    python = directory + "/bin/python"
    return [
        f"uv pip check --python {python}",
        f"""{python} -I -c 'import json,sys,importlib.metadata as m; json.dump({{"versions":{{d.metadata["Name"]:d.version for d in m.distributions()}}}},open(sys.argv[1],"x"))' {directory}/inventory.json""",
        f"test -s {directory}/inventory.json",
    ]


def _tools(data: InstallPlan, *, uses_core: bool, installs_core: bool) -> list[str]:
    """Check the host tools and local inputs needed by this selection before changing any files."""
    selected = set(data.features)
    tools = ["bash"]
    files = []
    if uses_core and not data.existing:
        tools.append("python3.12")
    if installs_core:
        files.append(data.package)
    if selected & EXTERNAL.keys():
        tools.extend(["uv", "git", "sha256sum"])
        if (
            not data.offline
            and not data.verify_only
            and ("crystalflow" in selected or data.mattergen_download == "direct")
        ):
            tools.append("curl")
        if "crystalflow" in selected and not data.verify_only:
            tools.append("unzip")
        files.append(data.adapter)
    if selected & {"airss", "ase", "symmetrix", "torch_sim"} and data.ap_wheel:
        files.append(data.ap_wheel)
    files.extend(path for name, path in data.calculators.items() if name in selected and path)
    lines = [
        "uname -s",
        'test "$(uname -s)" = Linux',
        f"for tool in {' '.join(tools)}; do",
        '  command -v "$tool" || { echo "Missing: $tool"; exit 1; }',
        "done",
    ]
    if data.offline and (uses_core or selected & EXTERNAL.keys()):
        lines.append(f"ls -ld {_path(data.wheelhouse)}")
    for path in files:
        quoted = _path(path)
        lines.append(f"ls -ld {quoted}")
        if path.endswith(".whl"):
            lines.append(f"sha256sum {quoted}")
    return lines


def _snippet(lines: list[str]) -> str:
    """Fail inside a subshell, leaving the user's interactive shell open."""
    return "(\n  set -eo pipefail\n  umask 077\n  " + "\n  ".join(lines) + "\n)"


def installation_plan(data: InstallPlan):
    """Build the copy-only wizard and the compatible per-feature recipes from the same commands."""
    if not data.features:
        raise ValueError("Select at least one feature")
    selected = set(data.features)
    paths = [str(PurePosixPath(p)) for p in [data.core, *(getattr(data, n) for n in EXTERNAL if n in selected)]]
    if len(set(paths)) != len(paths):
        raise ValueError("Choose separate directories for Core, MatterGen and CrystalFlow")
    core = _path(data.core)
    python = core + "/bin/python"
    wheels = f"--no-index --find-links {_path(data.wheelhouse)}" if data.offline else ""
    pip = f"{python} -m pip install" + (" " + wheels if wheels else "")
    uses_core = bool(selected & {"core", "tcsp", "pyxtal", "airss", "ase", "symmetrix", "torch_sim"})
    extras = sorted(selected & {"tcsp", "pyxtal"})
    installs_core = uses_core and (bool(extras) or not data.existing or "core" in selected)
    recipes: dict[str, list[str]] = {}
    guide = []

    def add(feature: str, phase: str, lines: list[str]):
        if phase != "tools":
            recipes.setdefault(feature, []).extend(lines)
        marker = f"[OK] {len(guide) + 1:02d}"
        command = _snippet([*lines, f"echo '{marker}'"])
        guide.append({"feature": feature, "phase": phase, "command": command, "marker": marker})

    if data.purpose != "install":
        if len(selected) != 1 or not selected <= EXTERNAL.keys():
            raise ValueError("Select a single generator to repair")
    else:
        add("linux", "tools", _tools(data, uses_core=uses_core, installs_core=installs_core))
    if uses_core:
        lines = [] if data.existing else [f"test ! -e {core} && python3.12 -m venv {core} || exit 1"]
        add("core", "core_environment", [*lines, f"{python} -V", f"{python} -m pip --version"])
        if installs_core:
            suffix = shlex.quote("[" + ",".join(extras) + "]") if extras else ""
            add("core", "core_install", [f"{pip} {_path(data.package)}{suffix}"])
        add("core", "core_check", [f"{python} -m pip check", f"{core}/bin/cryox agent --check"])
    if "tcsp" in selected:
        add(
            "tcsp",
            "database",
            [
                f"ls -ld {_path(data.sources)}/TCSP/{{data/data.csv,data/mixed_data4,data/matscholar-embedding.json,BERTOS/trained_models/ICSD_CN,BERTOS/tokenizer/vocab.txt}}"
            ],
        )
    if selected & {"airss", "ase", "symmetrix", "torch_sim"}:
        if data.ap_wheel:
            add("airss", "ap_install", [f"{pip} {_path(data.ap_wheel)}"])
        if "airss" in selected:
            add("airss", "search", ["command -v buildcell", f"{core}/bin/ap run search --help"])
        if selected & {"ase", "symmetrix", "torch_sim"}:
            add("airss", "relax", [f"{core}/bin/ap run relax --help"])
    calculators: dict[Literal["ase", "symmetrix", "torch_sim"], str] = {
        "ase": "ase mace-torch",
        "symmetrix": "symmetrix mace-torch",
        "torch_sim": "torch-sim-atomistic mace-torch",
    }
    for key, packages in calculators.items():
        if key in selected:
            wheel = data.calculators.get(key)
            if wheel:
                add(key, "calculator_install", [f"{pip} {_path(wheel)}"])
            add(
                key,
                "calculator_check",
                [
                    *(f"{python} -m pip show {package}" for package in packages.split()),
                    f"{python} -m pip check",
                    f"ls -ld {_path(data.weights)}",
                ],
            )
    for key in EXTERNAL:
        if key not in selected:
            continue
        if data.purpose in {"install", "adapter", "source"}:
            for phase, lines in _external(key, data, wheels):
                add(key, phase, lines)
        if data.purpose in {"install", "weights"}:
            for phase, lines in _weights(key, data):
                add(key + "_weights", phase, lines)
        if data.purpose in {"install", "inventory"}:
            add(key, "inventory", _inventory(key, data))
    if "slurm" in selected:
        add("slurm", "scheduler", [f"command -v {tool}" for tool in ("sbatch", "squeue", "sacct", "scancel", "srun")])
    if "gpu" in selected:
        add("gpu", "device", ["nvidia-smi"])
    steps = [{"key": key, "command": _snippet(lines)} for key, lines in recipes.items()]
    return {"steps": steps, "guide": guide, "offline": data.offline}
