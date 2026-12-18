"""TCSP resource layout and algorithm-specific configuration policy."""

from pathlib import Path

from cryoxplorer.generation.parameters import PROTOTYPE, validate_parameters

TCSP_PATHS = {
    "database": "data/data.csv",
    "template_dir": "data/mixed_data4",
    "embeddings": "data/matscholar-embedding.json",
    "model_dir": "BERTOS/trained_models/ICSD_CN",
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


def normalize_config(data, path, runtime_options):
    if set(runtime_options) - {"topn"}:
        raise ValueError(f"Unsupported TCSP runtime options: {sorted(set(runtime_options) - {'topn'})}")
    topn = runtime_options.get("topn", 10)
    if isinstance(topn, bool) or not isinstance(topn, int) or topn < 1:
        raise ValueError("topn must be a positive integer")
    allowed = {"resource_root", "save_metadata", "allow_oxidation_fallback", "target_space_group", *TCSP_PATHS}
    if set(data) - allowed:
        raise ValueError(f"Unsupported tcsp settings (runtime options belong on CLI): {sorted(set(data) - allowed)}")
    metadata = data.get("save_metadata", False)
    if not isinstance(metadata, bool):
        raise ValueError("TCSP save_metadata must be a boolean")
    controls = {key: data[key] for key in ("allow_oxidation_fallback", "target_space_group") if key in data}
    validate_parameters(controls, PROTOTYPE)
    value = data.get("resource_root")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"TCSP requires resource_root in {path}; use --generator-config to select another YAML")
    root = Path(value).expanduser()
    root = (path.parent / root).resolve() if not root.is_absolute() else root.resolve()
    for key in TCSP_PATHS:
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            raise ValueError(f"TCSP {key} must be a nonempty path")
    settings = {**data, "resource_root": str(root), "save_metadata": metadata}
    return {
        "resource_root": str(root),
        "save_metadata": metadata,
        "topn": topn,
        **controls,
        **{key: str(value) for key, value in tcsp_resource_paths(settings, validate=True).items()},
    }
