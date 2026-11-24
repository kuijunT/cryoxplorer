"""Local asset checks shared by the two external model Adapters; no model imports."""
import json
from pathlib import Path
import subprocess

EXTERNAL = Path(__file__).resolve().parents[3] / "external/generators"


def normalize(data, path, runtime_options, *, project, commit, defaults):
    allowed = {"model_dir", "source_root", "environment_file", "seed", "sampling_batch_size", *defaults}
    if runtime_options or set(data) - allowed:
        raise ValueError(f"Unsupported {project} settings or runtime options")
    config = {"sampling_batch_size": 2, **defaults, **data}
    for field in ("seed", "sampling_batch_size", *( ["ode_steps"] if project == "crystalflow" else [])):
        value = config.get(field)
        if type(value) is not int or value < (0 if field == "seed" else 1) or (field == "seed" and value >= 2**32):
            raise ValueError(f"Invalid {project} {field}")
    for field in ("model_dir", "source_root", "environment_file"):
        value = config.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{project} requires {field}")
        config[field] = str((path.parent / Path(value).expanduser()).resolve())
    root = Path(config["source_root"])
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if actual != commit:
        raise ValueError(f"{project} requires source commit {commit}")
    config.update(source_commit=commit, external_files={name: str(EXTERNAL / name)
                  for name in (f"cryox_{project}.py", "cryox_cells.py")})
    environment = json.loads(Path(config["environment_file"]).read_text())
    if not isinstance(environment.get("versions"), dict):
        raise ValueError("environment_file requires a versions mapping")
    return config


def resource_files(config, project):
    root, model = Path(config["source_root"]), Path(config["model_dir"])
    files = [Path(config["environment_file"]), *map(Path, config["external_files"].values()),
             Path(__file__), Path(__file__).with_name(project + ".py")]
    if project == "mattergen":
        files += [model / "config.yaml", model / "checkpoints/last.ckpt"]
        files += list((root / "mattergen").rglob("*.py")) + list((root / "mattergen").rglob("*.yaml"))
    else:
        checkpoints = list(model.glob("*.ckpt"))
        if len(checkpoints) != 1:
            raise ValueError("CrystalFlow requires exactly one checkpoint")
        files += checkpoints + [model / name for name in
                                ("hparams.yaml", "lattice_scaler.pt", "prop_scalers.pt", "prop_scaler.pt")]
        files += list((root / "diffcsp").rglob("*.py")) + list((root / "scripts").glob("*.py"))
    for file in files:
        if not file.is_file() or file.is_symlink():
            raise ValueError(f"Missing or unsafe model resource: {file}")
        if file.suffix == ".ckpt":
            with file.open("rb") as stream:
                if stream.read(128).startswith(b"version https://git-lfs"):
                    raise ValueError(f"Checkpoint is an LFS pointer: {file}")
    return sorted(set(file.resolve() for file in files))
