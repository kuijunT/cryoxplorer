"""Load YAML and delegate algorithm policy to the selected Generator Adapter."""

from pathlib import Path

import yaml

from cryoxplorer.generation.registry import generator_adapter

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent


def load_generator_config(name: str, filename: Path | None = None, *, runtime_options=None) -> dict:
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
    return normalize_generator_config(name, data, path, runtime_options=runtime_options)


def normalize_generator_config(name, data, path, *, runtime_options=None):
    """Apply identical adapter and relative-path rules to file and in-memory settings."""
    adapter = generator_adapter(name)
    if not isinstance(data, dict) or any(not isinstance(key, str) for key in data):
        raise ValueError("Generator configuration must be a YAML mapping with string keys")
    data = data.copy()
    has_runtime = "runtime" in data
    runtime = data.pop("runtime", None)
    config = adapter.normalize_config(data, path, dict(runtime_options or {}))
    if has_runtime:
        from cryoxplorer.generation.runtime import normalize_runtime

        config["runtime"] = normalize_runtime(runtime, path.parent)
    return config


def tcsp_resource_paths(config, *, validate=False):
    """Retain the existing public resolver entry; policy lives with TCSP."""
    from cryoxplorer.generation.tcsp.config import tcsp_resource_paths as resolve

    return resolve(config, validate=validate)
