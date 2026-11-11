"""Generator resource YAML settings; runtime counts and template selection belong on CLI."""

from pathlib import Path

import yaml

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent
TCSP_PATHS = {
    "database": "data/data.csv", "template_dir": "data/mixed_data4",
    "embeddings": "data/matscholar-embedding.json", "model_dir": "BERTOS/trained_models/ICSD_CN",
    "tokenizer_dir": "BERTOS/tokenizer",
}


def tcsp_resource_paths(config, *, validate=False):
    """One layout resolver, also retaining the layout of previously frozen resource_root-only runs."""
    root = Path(config["resource_root"])
    paths = {}
    for key, relative in TCSP_PATHS.items():
        value = Path(config.get(key, relative)).expanduser()
        paths[key] = (root / value).resolve()
    if validate:
        for key, path in paths.items():
            valid = path.is_file() if key in {"database", "embeddings"} else path.is_dir()
            if not valid:
                raise FileNotFoundError(f"Missing TCSP resource {key}: {path}")
    return paths


def load_generator_config(name: str, filename: Path | None = None) -> dict:
    if name not in {"airss", "tcsp"}:
        raise ValueError(f"Unknown generator: {name}")
    path = Path(filename).expanduser().resolve() if filename is not None else DEFAULT_CONFIG_DIR / f"{name}.yaml"
    if not path.is_file():
        if filename is not None:
            raise FileNotFoundError(f"Generator configuration not found: {path}")
        data = {}
    else:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            if data is None:
                data = {}
        except (yaml.YAMLError, UnicodeError) as error:
            raise ValueError(f"Invalid generator YAML {path}: {error}") from error
    if not isinstance(data, dict) or any(not isinstance(key, str) for key in data):
        raise ValueError("Generator configuration must be a YAML mapping with string keys")
    allowed = {"seed_cell"} if name == "airss" else {"resource_root", "save_metadata", *TCSP_PATHS}
    if set(data) - allowed:
        raise ValueError(f"Unsupported {name} settings (runtime options belong on CLI): {sorted(set(data) - allowed)}")
    if name == "airss":
        value = data.get("seed_cell", "ref_seed.cell")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("AIRSS seed_cell must be a nonempty path")
        seed = Path(value).expanduser()
        # Empty/missing AIRSS config preserves its original working-directory fallback.
        if not seed.is_absolute() and "seed_cell" in data:
            seed = path.parent / seed
        return {"seed_cell": str(seed.resolve())}
    metadata = data.get("save_metadata", False)
    if not isinstance(metadata, bool):
        raise ValueError("TCSP save_metadata must be a boolean")
    value = data.get("resource_root")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"TCSP requires resource_root in {path}; use --generator-config to select another YAML")
    root = Path(value).expanduser()
    root = (path.parent / root).resolve() if not root.is_absolute() else root.resolve()
    for key in TCSP_PATHS:
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            raise ValueError(f"TCSP {key} must be a nonempty path")
    settings = {**data, "resource_root": str(root), "save_metadata": metadata}
    return {"resource_root": str(root), "save_metadata": metadata,
            **{key: str(value) for key, value in tcsp_resource_paths(settings, validate=True).items()}}
