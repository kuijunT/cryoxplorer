"""Ensure a single offline download cannot silently mix released client and connector files."""

import hashlib
import io
import json
import tarfile
from zipfile import ZipFile

import pytest
from scripts import bundle_workbench as bundle


def _zip(path, files):
    with ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)


def _tar(path, files):
    with tarfile.open(path, "w:gz") as archive:
        for name, data in files.items():
            entry = tarfile.TarInfo(f"{path.name.removesuffix('.tar.gz')}/{name}")
            entry.mode = 0o755 if name == "CryoXplorer" else 0o644
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))


def _release(tmp_path, monkeypatch, *, changed=None):
    """Use tiny synthetic release archives, without invoking a native launcher."""
    guide = bundle.ROOT / "desktop/START-HERE.html"
    monkeypatch.setattr(bundle, "ROOT", tmp_path)
    version = bundle.CLIENT_VERSION
    name = f"CryoXplorer-{version}"
    dist = tmp_path / "dist"
    dist.mkdir()
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desktop/START-HERE.html").write_bytes(guide.read_bytes())
    projects = (tmp_path, tmp_path / "external/generators", tmp_path / "client")
    for project, component in zip(projects, ("cryoxplorer", "cryoxplorer-generators", "cryox-client"), strict=True):
        project.mkdir(parents=True, exist_ok=True)
        (project / "pyproject.toml").write_text(f'[project]\nname="{component}"\nversion="{version}"\n')
    core, connectors, client = (bundle._wheel(dist, project) for project in projects)
    adapters = {f"cryox_{key}.py": key.encode() for key in ("cells", "crystalflow", "mattergen")}
    for filename, data in adapters.items():
        (projects[1] / filename).write_bytes(data)
    prefix = f"cryoxplorer-{version}.data/data/share/cryoxplorer/generators/"
    _zip(core, {prefix + key: value for key, value in adapters.items()})
    if changed == "adapter":
        adapters["cryox_mattergen.py"] = b"stale adapter"
    _zip(connectors, adapters)
    probe = tmp_path / "src/cryoxplorer/agent/node.py"
    probe.parent.mkdir(parents=True)
    probe.write_bytes(b"new probe" if changed == "probe" else b"probe")
    packages = {"cryox_client/remote_node.txt": b"probe", f"cryox_client-{version}.dist-info/METADATA": b"metadata"}
    assets = ("index.html", "crystal.svg", "crystal.ico", "THIRD_PARTY_NOTICES.txt")
    for asset in assets:
        relative = f"cryox_client/static/{asset}"
        target = tmp_path / "client/src" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        packages[relative] = asset.encode()
        target.write_bytes(packages[relative])
    _zip(client, packages)
    desktop = f"{name}-windows-desktop-x86_64"
    files = {f"_runtime/Lib/site-packages/{k}": v for k, v in packages.items()}
    for file in (
        "CryoXplorer.exe",
        "CryoXplorer-SSH.cmd",
        "CryoXplorer-Browser.cmd",
        "_runtime/CryoXplorer-Askpass.exe",
    ):
        files[file] = b"launcher"
    files[f"Linux-Core/{core.name}"] = core.read_bytes()
    files[f"Linux-Core/{connectors.name}"] = b"old" if changed == "companion" else connectors.read_bytes()
    if changed == "private":
        files["workbench.md"] = b"source /home/example/.venv/bin/activate"
    _zip(dist / f"{desktop}.zip", {f"{desktop}/{k}": v for k, v in files.items()})
    linux = {f"_internal/{k}": v for k, v in packages.items()}
    if changed == "url":
        linux[f"_internal/cryox_client-{version}.dist-info/direct_url.json"] = b"local path"
    if changed == "asset":
        linux["_internal/cryox_client/static/index.html"] = b"different"
    if changed != "binary":
        linux["CryoXplorer"] = b"Linux launcher"
    _tar(dist / f"{name}-linux-x86_64.tar.gz", linux)
    return dist


def test_complete_release_preserves_launchers_and_verifiable_companions(tmp_path, monkeypatch):
    dist = _release(tmp_path, monkeypatch)
    monkeypatch.setattr("sys.argv", ["bundle_workbench.py", "complete", "--dist", str(dist)])
    bundle.main()
    result = next(dist.glob("*-complete-*.zip"))
    root = result.stem + "/"
    with ZipFile(result) as archive:
        assert archive.read(root + "CryoXplorer.exe") == b"launcher"
        guide = archive.read(root + "START-HERE.html").decode()
        assert "{{" not in guide and "structure-samples.zip" not in guide
        for file in dist.glob("*.whl"):
            target = "Linux-Client" if file.name.startswith("cryox_client") else "Linux-Core"
            assert archive.read(root + target + "/" + file.name) == file.read_bytes()
        sums = archive.read(root + "SHA256SUMS").decode().splitlines()
        assert len(sums) + 1 == len(archive.namelist())
        for line in sums:
            digest, name = line.split("  ")
            assert hashlib.sha256(archive.read(root + name)).hexdigest() == digest


@pytest.mark.parametrize(
    "changed,problem",
    [
        ("adapter", "cryox_mattergen.py"),
        ("companion", "Stale desktop companion"),
        ("asset", "client files differ"),
        ("url", "local installation path"),
        ("binary", "executable Linux client"),
        ("probe", "SSH probe"),
        ("private", "workbench.md"),
    ],
)
def test_reject_mixed_or_incomplete_release(tmp_path, monkeypatch, changed, problem):
    dist = _release(tmp_path, monkeypatch, changed=changed)
    with pytest.raises(ValueError, match=problem):
        bundle._complete(tmp_path / "complete", dist, None)
    assert not list(dist.glob("*-complete-*.zip"))


def test_verify_sample_contents_not_just_inventory(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "ROOT", tmp_path)
    evidence = tmp_path / "docs/validation/samples"
    evidence.mkdir(parents=True)
    (evidence.parent / "generator.zh-CN.md").write_text(
        "[guide](../generation-controls.md) [records](samples/samples.json)"
    )
    folder = tmp_path / "bundle"
    folder.mkdir()
    entry = {
        "suite": "test",
        "case": "Si",
        "task_id": "1",
        "cells": [{"sample": 1, "cell_sha256": hashlib.sha256(b"Si").hexdigest()}],
    }
    samples = json.dumps({"runs": [entry]}).encode()
    (evidence / "samples.json").write_bytes(samples)
    path = tmp_path / "samples.zip"
    _zip(path, {"samples.json": samples, "test/Si/1/001.cell": b"edited"})
    with pytest.raises(ValueError, match="Changed structure sample"):
        bundle._samples(folder, path)
    _zip(path, {"samples.json": samples, "test/Si/1/001.cell": b"Si"})
    bundle._samples(folder, path)
    assert (folder / "structure-samples.zip").read_bytes() == path.read_bytes()
    assert (folder / "generator-validation/samples.json").read_bytes() == samples
    assert (folder / "generator-validation.zh-CN.md").read_text() == (
        "[guide](generation-controls.md) [records](generator-validation/samples.json)"
    )
