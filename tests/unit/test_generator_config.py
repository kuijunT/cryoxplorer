from pathlib import Path

import pytest
import yaml

from cryoxplorer.config import generators


@pytest.fixture
def resource_root(tmp_path):
    root = tmp_path / "resources"
    for relative in ("data/mixed_data4", "BERTOS/trained_models/ICSD_CN", "BERTOS/tokenizer"):
        (root / relative).mkdir(parents=True)
    for relative in ("data/data.csv", "data/matscholar-embedding.json"):
        (root / relative).write_text("{}")
    return root


def test_automatic_and_custom_configuration(tmp_path, resource_root, monkeypatch):
    monkeypatch.setattr(generators, "DEFAULT_CONFIG_DIR", tmp_path)
    monkeypatch.chdir(tmp_path)
    assert generators.load_generator_config("airss") == {"seed_cell": str(tmp_path / "ref_seed.cell")}
    with pytest.raises(ValueError, match="resource_root"):
        generators.load_generator_config("tcsp")
    default = tmp_path / "tcsp.yaml"
    default.write_text("# Resources are relative to this YAML\nresource_root: resources\nsave_metadata: false\n")
    config = generators.load_generator_config("tcsp")
    assert config["database"] == str(resource_root / "data/data.csv")
    assert config["model_dir"] == str(resource_root / "BERTOS/trained_models/ICSD_CN")
    assert config["topn"] == 10 and config["save_metadata"] is False
    custom = tmp_path / "custom.yaml"
    custom.write_text(yaml.safe_dump({"resource_root": str(resource_root), "save_metadata": True}))
    assert generators.load_generator_config("tcsp", custom)["save_metadata"] is True
    with pytest.raises(FileNotFoundError):
        generators.load_generator_config("airss", tmp_path / "missing.yaml")


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"formula": "Si"},
        {"backend": "ase"},
        {"model": "x"},
        {"topn": 1},
        {"save_metadata": 1},
        {"resource_root": 3},
        {"database": 2},
    ],
)
def test_invalid_configuration(tmp_path, resource_root, data):
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"resource_root": str(resource_root), **data} if isinstance(data, dict) else data))
    with pytest.raises(ValueError):
        generators.load_generator_config("tcsp", path)


def test_invalid_yaml_and_missing_resources(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("{")
    with pytest.raises(ValueError, match="Invalid generator YAML"):
        generators.load_generator_config("tcsp", path)
    path.write_text(yaml.safe_dump({"resource_root": str(tmp_path)}))
    with pytest.raises(FileNotFoundError, match="TCSP resource"):
        generators.load_generator_config("tcsp", path)
    with pytest.raises(ValueError, match="Unknown generator"):
        generators.load_generator_config("missing")


def test_packaged_defaults_are_available_outside_project(tmp_path, monkeypatch):
    from importlib.resources import files

    monkeypatch.chdir(tmp_path)
    assert generators.DEFAULT_CONFIG_DIR == Path(generators.__file__).resolve().parent
    resources = files("cryoxplorer.config")
    assert "seed_cell" in yaml.safe_load(resources.joinpath("airss.yaml").read_text())
    assert "resource_root" in yaml.safe_load(resources.joinpath("tcsp.yaml").read_text())
    assert "seed_cell" in generators.load_generator_config("airss")


def test_airss_relative_path_and_empty_config(tmp_path, monkeypatch):
    monkeypatch.setattr(generators, "DEFAULT_CONFIG_DIR", tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "airss.yaml").write_text("# No overrides\n")
    assert generators.load_generator_config("airss") == {"seed_cell": str(tmp_path / "ref_seed.cell")}
    (tmp_path / "airss.yaml").write_text("seed_cell: input/custom.cell\n")
    assert generators.load_generator_config("airss")["seed_cell"] == str(tmp_path / "input/custom.cell")


def test_resource_overrides_all_use_resource_root(tmp_path, resource_root):
    database = resource_root / "custom.csv"
    database.write_text("test")
    model = tmp_path / "separate-model"
    model.mkdir()
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"resource_root": "resources", "database": "custom.csv", "model_dir": str(model)}))
    config = generators.load_generator_config("tcsp", path)
    assert config["database"] == str(database) and config["model_dir"] == str(model)
    assert generators.tcsp_resource_paths(config, validate=True)["tokenizer_dir"] == (
        resource_root / "BERTOS/tokenizer"
    )


@pytest.mark.parametrize(
    "content",
    ["1: value\nother: value\n", "!!python/object/apply:os.system ['false']", "database: [\n", "---\n{}\n---\n{}\n"],
)
def test_unsafe_or_invalid_yaml_is_rejected(tmp_path, content):
    path = tmp_path / "invalid.yaml"
    path.write_text(content)
    with pytest.raises(ValueError):
        generators.load_generator_config("tcsp", path)
