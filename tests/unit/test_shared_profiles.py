"""Shared model discovery, legacy profile compatibility and submission boundaries."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from cryoxplorer.agent.generators import structured
from cryoxplorer.agent.resources import Resources
from cryoxplorer.agent.service import Agent
from cryoxplorer.generation.models import CHECKPOINTS, MODEL_FILES, MODELS


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """Build tiny local file trees with distinct pinned digests. Never execute the interpreter."""
    agent = Agent(Resources(tmp_path / "workspace"))
    env = tmp_path / "venv"
    (env / "bin").mkdir(parents=True)
    (env / "bin/python").symlink_to(sys.executable)
    (env / "inventory.json").write_text('{"versions":{"torch":"2.3.1"}}')

    def family(kind, selected=None):
        src = tmp_path / kind
        root = src / "model"
        root.mkdir(parents=True)
        if kind == "mattergen":
            source = src / "mattergen/common/utils/globals.py"
            source.parent.mkdir(parents=True)
            source.write_text("# test")
        else:
            (src / "diffcsp").mkdir()
        for model in MODELS[kind] if selected is None else selected:
            directory = root / model
            weights = directory / ("checkpoints/last.ckpt" if kind == "mattergen" else "release.ckpt")
            weights.parent.mkdir(parents=True)
            weights.write_text(model)
            monkeypatch.setitem(CHECKPOINTS, model, hashlib.sha256(weights.read_bytes()).hexdigest())
            for key in MODEL_FILES[model]:
                path = directory / key
                path.write_text(key)
                monkeypatch.setitem(MODEL_FILES[model], key, hashlib.sha256(path.read_bytes()).hexdigest())
        return {
            "kind": kind,
            "mode": "shared",
            "name": kind + "-01",
            "paths": {
                "source_root": str(src),
                "environment": str(env),
                "environment_file": str(env / "inventory.json"),
                "model_root": str(root),
            },
        }

    return agent, family


def _save(agent, entry):
    preview = agent.handle("registration_preview", {"entry": entry})
    agent.handle("registration_save", {"entry": entry, "preview": preview["preview"], "confirmed": True})
    return preview


@pytest.mark.parametrize("kind", MODELS)
def test_single_registration_all_models(setup, kind):
    agent, family = setup
    entry = family(kind)
    preview = _save(agent, entry)
    assert {row["model_id"] for row in preview["models"] if row["status"] == "ready"} == set(MODELS[kind])
    agent = Agent(agent.site)
    assert "shared_generator_profiles" in agent.handle("check", {})["features"]
    assert agent.handle("registrations", {})["entries"] == [entry]
    catalog = agent.handle("generators", {})
    assert len(catalog["profiles"]) == len(MODELS[kind])
    for profile in catalog["profiles"]:
        model = profile["model_id"]
        mode = MODELS[kind][model][0]
        assert profile["available"] and profile["shared_name"] == entry["name"]
        assert "model_root" not in profile and "model_dir" not in profile
        task = {"task_id": "one", "generation_mode": mode, "conditions": {}}
        form = {"name": kind, "model_id": model, "mode": mode, "tasks": [task], "parameters": {}}
        settings = {"profile": profile["name"], "generation": form}
        _, config, _, _ = structured(agent.resources, settings)
        assert config["model_dir"] == str(Path(entry["paths"]["model_root"]) / model)
        with pytest.raises(ValueError, match="does not match"):
            structured(agent.resources, {**settings, "generation": {**form, "model_id": "other"}})


def test_partial_weights_rediscovery_and_stale_preview(setup):
    agent, family = setup
    entry = family("mattergen", ["mattergen_base", "mp_20_base", "chemical_system", "dft_band_gap"])
    root = Path(entry["paths"]["model_root"])
    lfs = root / "mp_20_base/checkpoints/last.ckpt"
    lfs.write_text("version https://git-lfs.github.com/spec/v1")
    (root / "dft_band_gap/config.yaml").unlink()
    weights = root / "chemical_system/checkpoints/last.ckpt"
    weights.write_text("corrupt")
    preview = agent.handle("registration_preview", {"entry": entry})
    states = {row["model_id"]: row["status"] for row in preview["models"]}
    assert states["mattergen_base"] == "ready" and states["mp_20_base"] == "invalid"
    assert states["chemical_system"] == "invalid" and states["dft_band_gap"] == states["space_group"] == "missing"
    weights.write_text("chemical_system")
    with pytest.raises(ValueError, match="fresh registration"):
        agent.handle("registration_save", {"entry": entry, "confirmed": True, "preview": preview["preview"]})
    _save(agent, entry)
    assert sum(p["available"] for p in agent.handle("generators", {})["profiles"]) == 2
    lfs.write_text("mp_20_base")
    assert sum(p["available"] for p in agent.handle("generators", {})["profiles"]) == 3
    weights.unlink()
    weights.symlink_to(lfs)
    assert sum(p["available"] for p in agent.handle("generators", {})["profiles"]) == 2


def test_old_profile_names_still_resolve(setup):
    agent, family = setup
    entry = family("crystalflow", ["CSP-mp-20"])
    paths = dict(entry["paths"])
    paths["model_dir"] = str(Path(paths.pop("model_root")) / "CSP-mp-20")
    for name in ("crystalflow-01", "crystalflow-02"):
        _save(agent, dict(entry, mode="formula", paths=paths, name=name))
    previous = agent.site.workspace / ".cryoxplorer/resources.json"
    original = previous.read_bytes()
    _save(agent, entry)
    assert previous.read_bytes() == original
    assert len(json.loads(previous.read_bytes())) == 2
    assert agent.handle("registrations", {})["entries"] == [entry]
    visible = [p for p in agent.handle("generators", {})["profiles"] if p["available"]]
    assert len(visible) == 1 and sorted(visible[0]["aliases"]) == ["crystalflow-01", "crystalflow-02"]
    for alias in visible[0]["aliases"]:
        assert agent.resources.profiles[alias]["config"] == agent.resources.profiles[visible[0]["name"]]["config"]
    with pytest.raises(ValueError, match="new short"):
        _save(agent, entry)


@pytest.mark.parametrize("kind", MODELS)
def test_zero_valid_models_can_be_inspected_but_not_saved(setup, kind):
    agent, family = setup
    entry = family(kind, [])
    result = agent.handle("registration_preview", {"entry": entry})
    assert {r["status"] for r in result["models"]} == {"missing"}
    with pytest.raises(ValueError, match="No verified model"):
        _save(agent, entry)
    assert agent.handle("registrations", {})["entries"] == []
    entry["paths"]["model_dir"] = entry["paths"]["model_root"]
    with pytest.raises(ValueError, match="fields"):
        agent.handle("registration_preview", {"entry": entry})


def test_checked_directory_cannot_be_replaced_by_a_link_for_submission(setup, tmp_path):
    agent, family = setup
    entry = family("crystalflow")
    _save(agent, entry)
    profiles = agent.handle("generators", {})["profiles"]
    folder = Path(entry["paths"]["model_root"]) / "DNG-mp-20"
    original = tmp_path / "original"
    folder.rename(original)
    folder.symlink_to(original, target_is_directory=True)
    selected = next(p for p in profiles if p["model_id"] == "DNG-mp-20")
    form = {
        "name": "crystalflow",
        "model_id": "DNG-mp-20",
        "mode": "unconditional",
        "tasks": [{"task_id": "a", "generation_mode": "unconditional", "conditions": {}}],
    }
    with pytest.raises(ValueError, match="symbolic links"):
        structured(agent.resources, {"profile": selected["name"], "generation": form})
    availability = {p["model_id"]: p["available"] for p in agent.handle("generators", {})["profiles"]}
    assert not availability["DNG-mp-20"] and sum(availability.values()) == 3


def test_alias_requires_identical_runtime_and_does_not_shadow_another_registration(setup, tmp_path):
    agent, family = setup
    entry = family("mattergen", ["chemical_system"])
    paths = dict(entry["paths"])
    paths["model_dir"] = str(Path(paths.pop("model_root")) / "chemical_system")
    other = tmp_path / "different.json"
    other.write_text('{"versions":{"torch":"2.3.1"}}')
    old = dict(entry, mode="chemical_system", paths={**paths, "environment_file": str(other)})
    _save(agent, old)
    with pytest.raises(ValueError, match="new short"):
        _save(agent, entry)
    _save(agent, {**entry, "name": "separate"})
    assert len(agent.handle("registrations", {})["entries"]) == 2
    with pytest.raises(ValueError, match="already configured"):
        _save(agent, {**entry, "name": "duplicate"})
    with pytest.raises(ValueError, match="new short"):
        _save(agent, {**old, "name": "separate(chemical_system)"})
    assert sum(p["available"] for p in agent.handle("generators", {})["profiles"]) == 2


def test_invalid_registry_is_rejected_without_consuming_a_path(setup):
    agent, family = setup
    entry = family("mattergen", ["space_group"])
    _save(agent, entry)
    registry = agent.site.workspace / ".cryoxplorer/generator_profiles.json"
    for bad in (dict(entry, kind=[]), dict(entry, paths={**entry["paths"], "model_root": 3}), dict(entry, mode=None)):
        registry.write_text(json.dumps({entry["name"]: bad}))
        with pytest.raises(ValueError, match="Invalid resource registration"):
            agent.handle("generators", {})


def test_crystalflow_rescan_distinguishes_incomplete_and_ambiguous_folders(setup):
    agent, family = setup
    entry = family("crystalflow")
    root = Path(entry["paths"]["model_root"])
    (root / "CSP-mp-20/release.ckpt").unlink()
    (root / "DNG-mp-20/second.ckpt").write_text("another")
    (root / "CSP-mp-calypso-60/hparams.yaml").write_bytes(b"")
    rows = {row["model_id"]: row for row in _save(agent, entry)["models"]}
    assert rows["CSP-mp-20"]["status"] == "missing"
    assert rows["CSP-mp-20"]["reason"] == "*.ckpt"
    assert rows["DNG-mp-20"]["status"] == "invalid"
    assert "exactly one" in rows["DNG-mp-20"]["reason"]
    assert rows["CSP-mp-calypso-60"]["status"] == "invalid"
    assert "hparams.yaml" in rows["CSP-mp-calypso-60"]["reason"]
    assert rows["DNG-mp-20-Ef"]["status"] == "ready"
    (root / "DNG-mp-20/second.ckpt").unlink()
    assert sum(p["available"] for p in agent.handle("generators", {})["profiles"]) == 2


def test_changed_during_digest_is_rejected_and_rechecked_after_repair(setup, monkeypatch):
    from cryoxplorer.agent import model_discovery

    agent, family = setup
    entry = family("mattergen", ["mp_20_base"])
    checkpoint = Path(entry["paths"]["model_root"]) / "mp_20_base/checkpoints/last.ckpt"
    original = model_discovery.digest

    def change_after_read(path):
        result = original(path)
        if path == checkpoint:
            checkpoint.write_bytes(b"changed during verification")
        return result

    monkeypatch.setattr(model_discovery, "digest", change_after_read)
    preview = agent.handle("registration_preview", {"entry": entry})
    row = next(item for item in preview["models"] if item["model_id"] == "mp_20_base")
    assert row["status"] == "invalid" and "changed during verification" in row["reason"]
    monkeypatch.setattr(model_discovery, "digest", original)
    checkpoint.write_text("mp_20_base")
    _save(agent, entry)
    assert sum(p["available"] for p in agent.handle("generators", {})["profiles"]) == 1


def test_shared_source_failure_stays_with_its_generator(setup):
    agent, family = setup
    mattergen = family("mattergen")
    _save(agent, mattergen)
    _save(agent, family("crystalflow"))
    source = Path(mattergen["paths"]["source_root"]) / "mattergen/common/utils/globals.py"
    source.unlink()
    profiles = agent.handle("generators", {})["profiles"]
    assert len(profiles) == 13
    for profile in profiles:
        if profile["generator"] == "mattergen":
            assert not profile["available"] and profile["model_status"] == "invalid"
            assert "globals.py" in profile["reason"]
        else:
            assert profile["available"]
    source.write_text("# restored")
    assert all(p["available"] for p in agent.handle("generators", {})["profiles"])


@pytest.fixture
def project(setup, monkeypatch):
    """Simulate a pinned checkout with installed connectors but no importable ML libraries."""
    from cryoxplorer.generation.deep_resources import EXTERNAL

    agent, family = setup

    def installation(kind, selected=None):
        entry = family(kind, selected)
        paths = entry["paths"]
        source = Path(paths["source_root"])
        (source / ".git").mkdir()
        lib = Path(paths["environment"]) / "lib/python3.11/site-packages"
        lib.mkdir(parents=True, exist_ok=True)
        for name in (f"cryox_{kind}.py", "cryox_cells.py"):
            (lib / name).write_bytes((EXTERNAL / name).read_bytes())
        monkeypatch.setattr(
            "cryoxplorer.agent.project_discovery.source_revision",
            lambda path: {
                "mattergen": "92423660a8bd70e83679086e88f88596d484dc16",
                "crystalflow": "9c25ff0245d787efd87c9d1d797a8968443608cc",
            }[kind],
        )
        return {"kind": kind, "environment": paths["environment"], "source_root": str(source)}

    return agent, installation


def _entry_for(result, kind):
    return {
        "kind": kind,
        "name": "test-01",
        "mode": "shared",
        "paths": result["paths"],
        "model_dirs": result["model_dirs"],
    }


@pytest.mark.parametrize(("kind", "folder"), [("mattergen", "checkpoints"), ("crystalflow", "ckpt-v1.0.0")])
def test_discovery_only_needs_two_paths(project, kind, folder):
    agent, install = project
    inputs = install(kind)
    source = Path(inputs["source_root"])
    (source / "model").rename(source / folder)
    assert "generator_project_discovery" in agent.handle("check", {})["features"]
    report = agent.handle("registration_discover", inputs)
    assert not agent.site.workspace.exists()
    assert report["paths"]["model_root"] == str(source / folder)
    assert report["paths"]["environment_file"] == str(Path(inputs["environment"]) / "inventory.json")
    assert all(check["state"] == "ready" for check in report["checks"].values())
    assert set(report["model_dirs"]) == set(MODELS[kind])
    _save(agent, _entry_for(report, kind))
    fresh = Agent(agent.site)
    assert all(p["available"] for p in fresh.handle("generators", {})["profiles"])
    for model, directory in report["model_dirs"].items():
        assert fresh.resources.profiles[f"test-01({model})"]["config"]["model_dir"] == directory


def test_mixed_models_are_indivisible_and_persist(project, tmp_path):
    agent, install = project
    inputs = install("mattergen", ["mattergen_base", "mp_20_base", "chemical_system"])
    source = Path(inputs["source_root"])
    legacy, official = source / "model", source / "checkpoints"
    official.mkdir()
    (legacy / "mp_20_base").rename(official / "mp_20_base")
    pointer = official / "chemical_system/checkpoints/last.ckpt"
    pointer.parent.mkdir(parents=True)
    pointer.write_text("version https://git-lfs.github.com/spec/v1")
    (pointer.parent.parent / "config.yaml").write_text("config.yaml")
    # Two broken halves cannot make one valid model.
    partial = official / "mattergen_base"
    partial.mkdir()
    (legacy / "mattergen_base/config.yaml").rename(partial / "config.yaml")
    result = agent.handle("registration_discover", inputs)
    assert result["model_dirs"] == {
        "chemical_system": str(legacy / "chemical_system"),
        "mp_20_base": str(official / "mp_20_base"),
    }
    assert next(row for row in result["models"] if row["model_id"] == "mattergen_base")["status"] != "ready"
    _save(agent, _entry_for(result, "mattergen"))
    again = Agent(agent.site)
    again.handle("check", {})
    assert again.resources.profiles["test-01(chemical_system)"]["config"]["model_dir"] == str(
        legacy / "chemical_system"
    )
    assert again.resources.profiles["test-01(mp_20_base)"]["config"]["model_dir"] == str(official / "mp_20_base")
    (partial / "config.yaml").rename(legacy / "mattergen_base/config.yaml")
    assert sum(p["available"] for p in again.handle("generators", {})["profiles"]) == 3


def test_existing_environment_and_override(project, tmp_path):
    import shutil

    agent, install = project
    inputs = install("mattergen", ["space_group"])
    source = Path(inputs["source_root"])
    relocated = tmp_path / "versions.json"
    (Path(inputs["environment"]) / "inventory.json").rename(relocated)
    prior = agent.handle("registration_discover", {**inputs, "environment_file": str(relocated)})
    _save(agent, _entry_for(prior, "mattergen"))
    shutil.copytree(source / "model", source / "checkpoints")
    found = agent.handle("registration_discover", {"kind": "mattergen", "source_root": str(source)})
    assert found["paths"]["environment"] == inputs["environment"]
    assert found["paths"]["environment_file"] == str(relocated)
    assert found["model_dirs"] == prior["model_dirs"]
    manual = agent.handle("registration_discover", {**inputs, "model_root": str(source / "checkpoints")})
    assert manual["model_dirs"]["space_group"] == str(source / "checkpoints/space_group")
    invalid = agent.handle("registration_discover", {**inputs, "environment_file": str(tmp_path / "bad.json")})
    assert invalid["checks"]["environment_file"]["state"] != "ready"


def test_source_marker_must_be_readable_and_unchanged_when_saving(project):
    import os

    agent, install = project
    inputs = install("mattergen", ["chemical_system"])
    marker = Path(inputs["source_root"]) / "mattergen/common/utils/globals.py"
    entry = _entry_for(agent.handle("registration_discover", inputs), "mattergen")
    preview = agent.handle("registration_preview", {"entry": entry})
    stat = marker.stat()
    marker.write_bytes(b"# edit")
    os.utime(marker, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    with pytest.raises(ValueError, match="fresh registration"):
        agent.handle("registration_save", {"entry": entry, "preview": preview["preview"], "confirmed": True})
    marker.write_bytes(b"")
    result = agent.handle("registration_discover", inputs)
    assert result["checks"]["source_root"]["state"] == "invalid"
    assert set(result["model_dirs"]) == {"chemical_system"}
    assert agent.handle("registrations", {})["entries"] == []


def test_discovery_reports_problems_independently(project, monkeypatch):
    agent, install = project
    inputs = install("crystalflow", ["DNG-mp-20"])
    env = Path(inputs["environment"])
    (env / "inventory.json").unlink()
    (env / "lib/python3.11/site-packages/cryox_cells.py").write_text("outdated")
    monkeypatch.setattr("cryoxplorer.agent.project_discovery.source_revision", lambda path: "wrong")
    result = agent.handle("registration_discover", inputs)
    assert result["checks"]["environment_file"]["state"] == "missing"
    assert result["checks"]["adapter"]["state"] == "invalid"
    assert result["checks"]["source_root"]["state"] == "invalid"
    assert result["checks"]["environment"]["state"] == "ready"
    assert len(result["model_dirs"]) == 1
    assert not agent.site.workspace.exists()
    with pytest.raises(ValueError):
        agent.handle("registration_discover", {**inputs, "command": "anything"})


def test_discovery_rejects_unsafe_overrides_and_rechecks_before_save(project, tmp_path):
    agent, install = project
    inputs = install("mattergen", ["chemical_system"])
    found = agent.handle("registration_discover", inputs)
    entry = _entry_for(found, "mattergen")
    for bad in (
        [],
        {"other": "/tmp/other"},
        {"chemical_system": "/tmp/bad"},
        {"chemical_system": "relative/chemical_system"},
    ):
        with pytest.raises(ValueError):
            _save(agent, dict(entry, model_dirs=bad))
    preview = agent.handle("registration_preview", {"entry": entry})
    (Path(inputs["environment"]) / "lib/python3.11/site-packages/cryox_mattergen.py").write_text("changed")
    with pytest.raises(ValueError):
        agent.handle("registration_save", {"entry": entry, "preview": preview["preview"], "confirmed": True})
    assert agent.handle("registrations", {})["entries"] == []


@pytest.mark.parametrize("kind", ["mattergen", "crystalflow"])
def test_old_root_can_be_absent_when_project_recovers_complete_models(setup, kind):
    """A new preflight and an old profile name must resolve the same verified copy."""
    from cryoxplorer.agent.registrations import merged

    agent, family = setup
    name = "chemical_system" if kind == "mattergen" else "CSP-mp-20"
    shared = family(kind, [name])
    paths = shared["paths"].copy()
    old = Path(paths.pop("model_root"))
    _save(
        agent,
        {
            "name": "previous",
            "kind": kind,
            "mode": MODELS[kind][name][0],
            "paths": dict(paths, model_dir=str(old / name)),
        },
    )
    _save(agent, shared)
    official = old.parent / ("checkpoints" if kind == "mattergen" else "ckpt-v1.0.0")
    old.rename(official)
    index = agent.site.workspace / ".cryoxplorer"
    before = {p.name: p.read_bytes() for p in index.glob("*.json")}
    profile = next(p for p in agent.handle("generators", {})["profiles"] if p["model_id"] == name)
    assert profile["available"] and profile["aliases"] == ["previous"]
    for selection in ["previous", profile["name"]]:
        resources = merged(agent.site, selected=selection)
        assert resources.profiles[selection]["config"]["model_dir"] == str(official / name)
    assert {p.name: p.read_bytes() for p in index.glob("*.json")} == before


def test_project_checks_are_fail_closed_for_replaced_inventory_and_adapter(project):
    import os

    agent, installation = project
    inputs = installation("mattergen", ["mattergen_base"])
    entry = _entry_for(agent.handle("registration_discover", inputs), inputs["kind"])
    preview = agent.handle("registration_preview", {"entry": entry})
    inventory = Path(entry["paths"]["environment_file"])
    old = inventory.stat()
    inventory.write_text('{"versions":{"torch":"2.3.2"}}')
    os.utime(inventory, ns=(old.st_atime_ns, old.st_mtime_ns))
    with pytest.raises(ValueError, match="fresh registration"):
        agent.handle("registration_save", {"entry": entry, "preview": preview["preview"], "confirmed": True})
    _save(agent, entry)
    lib = Path(inputs["environment"]) / "lib/python3.11/site-packages"
    (lib / "cryox_mattergen.py").write_text("changed")
    rows = agent.handle("generators", {})["profiles"]
    assert not any(p["available"] for p in rows)
    assert "connector" in rows[0]["reason"].lower()


def test_ambiguous_discovery_remains_read_only(project, monkeypatch, tmp_path):
    import shutil

    agent, installation = project
    inputs = installation("crystalflow", ["CSP-mp-20"])
    original = Path(inputs["environment"])
    choices = [tmp_path / i / "crystalflow" for i in ["env1", "env2"]]
    for folder in choices:
        shutil.copytree(original, folder, symlinks=True)
    monkeypatch.setattr("cryoxplorer.agent.project_discovery.python_environments", lambda: [str(p) for p in choices])
    inputs.pop("environment")
    report = agent.handle("registration_discover", inputs)
    assert report["checks"]["environment"]["reason"] == "ambiguous"
    assert not report["paths"].get("environment")
    assert report["interpreters"] == [str(p) for p in choices]
    assert report["checks"]["adapter"]["state"] == "unknown"
    assert not agent.site.workspace.exists()


@pytest.mark.parametrize("kind", ["mattergen", "crystalflow"])
def test_discovery_matches_the_frozen_generator_revision(kind, tmp_path, monkeypatch):
    """Project discovery must accept the same upstream commit as the generator."""
    from cryoxplorer.agent.project_discovery import SOURCE_COMMITS
    from cryoxplorer.generation import crystalflow, deep_resources, mattergen

    def check_revision(*args, project, commit, **kwargs):
        assert project == kind and commit == SOURCE_COMMITS[project]
        raise FileNotFoundError("checked revision")

    monkeypatch.setattr(deep_resources, "normalize", check_revision)
    generator = mattergen if kind == "mattergen" else crystalflow
    with pytest.raises(FileNotFoundError, match="checked revision"):
        generator.normalize_config({}, tmp_path, {})


def test_source_lookup_is_local_and_does_not_inherit_git_overrides(tmp_path, monkeypatch):
    """A shell pointing at a different checkout must not silently change the detected version."""
    import subprocess

    from cryoxplorer.agent.project_discovery import source_revision

    source = tmp_path / "a project"
    source.mkdir()
    with pytest.raises(FileNotFoundError, match="Missing .git"):
        source_revision(source)

    (source / ".git").mkdir()
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "another-project"))
    revision = "a" * 40

    def git(args, **kwargs):
        assert args == ["git", "--no-optional-locks", "-C", str(source), "rev-parse", "--verify", "HEAD"]
        assert not any(name.startswith("GIT_") for name in kwargs["env"])
        assert not kwargs.get("shell") and kwargs["timeout"] == 5
        return subprocess.CompletedProcess(args, 0, stdout=revision + "\n")

    monkeypatch.setattr(subprocess, "run", git)
    assert source_revision(source) == revision

    def timeout(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ValueError, match="Timed out"):
        source_revision(source)


def test_ambiguous_connectors_do_not_hide_models_or_inventory(project):
    """Avoid picking a connector from a different Python release in the same directory."""
    agent, install = project
    inputs = install("crystalflow", ["CSP-mp-20"])
    extra = Path(inputs["environment"]) / "lib/python3.10/site-packages"
    extra.mkdir(parents=True)
    (extra / "cryox_cells.py").write_text("unrelated")
    report = agent.handle("registration_discover", inputs)
    assert report["checks"]["adapter"]["state"] == "invalid"
    assert "Multiple Python" in report["checks"]["adapter"]["reason"]
    assert report["checks"]["environment_file"]["state"] == "ready"
    assert set(report["model_dirs"]) == {"CSP-mp-20"}
    assert not agent.site.workspace.exists()


def test_invalid_manual_inventory_does_not_silently_select_another_file(project, tmp_path):
    agent, install = project
    inputs = install("mattergen", ["space_group"])
    automatic = Path(inputs["environment"]) / "inventory.json"
    override = tmp_path / "custom.json"
    for raw, error in [(b'{"versions":{}}', "versions"), (b" " * (4 * 1024**2 + 1), "4 MiB")]:
        override.write_bytes(raw)
        report = agent.handle("registration_discover", {**inputs, "environment_file": str(override)})
        assert report["paths"]["environment_file"] == str(override)
        assert report["checks"]["environment_file"]["state"] == "invalid"
        assert error in report["checks"]["environment_file"]["reason"]
    restored = agent.handle("registration_discover", inputs)
    assert restored["checks"]["environment_file"]["state"] == "ready"
    assert restored["paths"]["environment_file"] == str(automatic)
    assert not agent.site.workspace.exists()
