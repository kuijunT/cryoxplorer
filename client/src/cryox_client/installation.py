"""Generate copy-only Linux Bash recipes without connecting to, or changing, a machine."""

import shlex
from pathlib import PurePosixPath
from typing import Literal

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
# reports/preparation/p4-20261118. A blank host cannot import Core.
MATTERGEN = {
    "mattergen_base": "81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef",
    "chemical_system": "4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e",
}
CRYSTALFLOW_ZIP = "e0fa32e383d46f8d051859d90e3a11313970cabca2b0688ac9d4ed6e0156d728"


def _download(url, destination):
    """Use a temporary file and an exclusive link even with older curl releases."""
    return [
        f"if ! test -e {destination}; then",
        f"  tmp=$(mktemp {destination}.XXXXXX)",
        """  trap 'rm -f "$tmp"' EXIT""",
        f'  curl --fail --location --retry 2 {url} -o "$tmp"',
        f'  ln "$tmp" {destination}',
        '  rm -f "$tmp"',
        "  trap - EXIT",
        "fi",
    ]


def _weights(name, data):
    """Verify existing files first. Never overwrite weights or a Git LFS pointer."""
    folder = _path(data.weights)
    lines = [] if data.offline else [f"mkdir -p {folder}"]
    if name == "mattergen":
        _, repo, commit = EXTERNAL[name]
        for model, digest in MATTERGEN.items():
            path = f"{folder}/{model}"
            source = f"{_path(data.sources)}/mattergen/checkpoints/{model}"
            weight = f"{path}/checkpoints/last.ckpt"
            if not data.offline:
                url = f"https://media.githubusercontent.com/media/{repo}/{commit}/checkpoints/{model}/checkpoints/last.ckpt"
                lines.extend(
                    [
                        f"mkdir -p {path}/checkpoints",
                        f"cp -n {source}/config.yaml {path}/config.yaml",
                        *_download(url, weight),
                    ]
                )
            lines.extend(
                [
                    f"cmp {source}/config.yaml {path}/config.yaml",
                    f'test "$(sha256sum < {weight} | cut -d " " -f1)" = {digest}',
                ]
            )
    else:
        archive = f"{folder}/ckpt-v1.0.0.zip"
        url = "https://github.com/ixsluo/CrystalFlow/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip"
        if not data.offline:
            lines.extend(_download(url, archive))
        lines.extend(
            [
                f"if test -e {archive}; then",
                f'  test "$(sha256sum < {archive} | cut -d " " -f1)" = {CRYSTALFLOW_ZIP}',
                f"  unzip -n {archive} 'ckpt-v1.0.0/CSP-mp-20/*' 'ckpt-v1.0.0/DNG-mp-20/*' -d {folder}",
                "fi",
            ]
        )
        for mode, filename, digest in [
            ("CSP", "epoch=2462-step=261078.ckpt", "b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2"),
            ("DNG", "epoch=2694-step=72765.ckpt", "abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780"),
        ]:
            weight = f"{folder}/ckpt-v1.0.0/{mode}-mp-20/{filename}"
            lines.append(f'test "$(sha256sum < {weight} | cut -d " " -f1)" = {digest}')
    return lines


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
    version, repo, commit = EXTERNAL[name]
    directory = _path(getattr(data, name))
    python = directory + "/bin/python"
    src = _path(data.sources) + "/" + name
    args = f"--python {python}" + (
        f" --offline {wheels}" if data.offline else " --default-index https://pypi.org/simple"
    )
    steps = []
    if not data.offline:
        steps.append(f"mkdir -p {_path(data.sources)}")
        steps.append(
            f"test -d {src}/.git || (GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/{repo}.git {src} && GIT_LFS_SKIP_SMUDGE=1 git -C {src} checkout --detach {commit})"
        )
    steps.append(f'test "$(git -C {src} rev-parse HEAD)" = {commit}')
    if name not in data.reuse:
        offline = "--offline " if data.offline else ""
        steps.append(f"test ! -e {directory} && uv venv {offline}--python {version} {directory} || exit 1")
    steps.append(f"{python} -V")
    if name == "crystalflow":
        lines = [
            "test $(uname -m) = x86_64",
            f"""{python} -I -c 'import sys; assert sys.version_info[:2] == (3, 11)'""",
            f"uv pip install {args} {' '.join(_crystalflow_wheels(data.offline))} torch-geometric==2.5.3 'numpy<2'",
            f"uv pip install {args} torch==2.3.1+cu121 'numpy<2' lightning==2.3.2 finetuning_scheduler==2.3.3 hydra-core omegaconf python-dotenv wandb swanlab rich p_tqdm pymatgen pyxtal smact matminer einops chemparse torchdyn 'setuptools<81'",
        ]
        steps.extend(lines)
    steps.extend(
        [
            f"(cd {src} && uv pip install {args} -e .)",
            f"uv pip install {args} --no-deps {_path(data.adapter)}",
            f"uv pip check --python {python}",
            f"""{python} -I -c 'import json,sys,importlib.metadata as m; json.dump({{"versions":{{d.metadata["Name"]:d.version for d in m.distributions()}}}},open(sys.argv[1],"x"))' {directory}/inventory.json""",
        ]
    )
    return steps


def installation_plan(data: InstallPlan):
    """Return separate, fail-fast snippets. No process, package resolver or network is invoked."""
    if not data.features:
        raise ValueError("Select at least one feature")
    steps = []

    def add(key, lines):
        steps.append({"key": key, "command": "(\n  set -eo pipefail\n  " + "\n  ".join(lines) + "\n)" if lines else ""})

    selected = set(data.features)
    paths = [str(PurePosixPath(p)) for p in [data.core, *(getattr(data, n) for n in EXTERNAL if n in selected)]]
    if len(set(paths)) != len(paths):
        raise ValueError("Choose separate directories for Core, MatterGen and CrystalFlow")
    core = _path(data.core)
    python = core + "/bin/python"
    wheels = f"--no-index --find-links {_path(data.wheelhouse)}" if data.offline else ""
    pip = f"{python} -m pip install" + (" " + wheels if wheels else "")
    if selected & {"core", "tcsp", "pyxtal", "airss", "ase", "symmetrix", "torch_sim"}:
        lines = [] if data.existing else [f"test ! -e {core} && python3.12 -m venv {core} || exit 1"]
        extras = sorted(selected & {"tcsp", "pyxtal"})
        suffix = shlex.quote("[" + ",".join(extras) + "]") if extras else ""
        lines.extend(
            [
                f"{python} -V",
                *(
                    [f"{pip} {_path(data.package)}{suffix}"]
                    if extras or not data.existing or "core" in selected
                    else []
                ),
                f"{python} -m pip check",
                f"{core}/bin/cryox agent --check",
            ]
        )
        add("core", lines)
    if "tcsp" in selected:
        add(
            "tcsp",
            [
                f"ls -ld {_path(data.sources)}/TCSP/{{data/data.csv,data/mixed_data4,data/matscholar-embedding.json,BERTOS/trained_models/ICSD_CN,BERTOS/tokenizer/vocab.txt}}"
            ],
        )
    if selected & {"airss", "ase", "symmetrix", "torch_sim"}:
        commands = [f"{pip} {_path(data.ap_wheel)}"] if data.ap_wheel else []
        if "airss" in selected:
            commands.extend(["command -v buildcell", f"{core}/bin/ap run search --help"])
        if selected & {"ase", "symmetrix", "torch_sim"}:
            commands.append(f"{core}/bin/ap run relax --help")
        add("airss", commands)
    calculators: dict[Literal["ase", "symmetrix", "torch_sim"], str] = {
        "ase": "ase mace-torch",
        "symmetrix": "symmetrix mace-torch",
        "torch_sim": "torch-sim-atomistic mace-torch",
    }
    for key, packages in calculators.items():
        if key in selected:
            wheel = data.calculators.get(key)
            add(
                key,
                [
                    *([f"{pip} {_path(wheel)}"] if wheel else []),
                    f"{python} -m pip show {packages}",
                    f"{python} -m pip check",
                    f"ls -ld {_path(data.weights)}",
                ],
            )
    for key in EXTERNAL:
        if key in selected:
            add(key, _external(key, data, wheels))
            add(key + "_weights", _weights(key, data))
    if "slurm" in selected:
        add("slurm", [f"command -v {tool}" for tool in ("sbatch", "squeue", "sacct", "scancel", "srun")])
    if "gpu" in selected:
        add("gpu", ["nvidia-smi"])
    return {"steps": steps, "offline": data.offline}
