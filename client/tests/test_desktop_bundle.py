"""Test offline Windows bundle construction without executing an external binary."""

import hashlib
import json
import shutil
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from desktop import fetch
from scripts import bundle_workbench as bundle


def test_relocatable_windowed_launcher(tmp_path):
    """Keep the launcher, private interpreter and application entry together after a move."""
    wheel = tmp_path / "launcher.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("distlib/w64.exe", b"gui-stub")
        archive.writestr("distlib/test.exe", b"wrong-stub")
        archive.writestr("distlib-0.dist-info/LICENSE.txt", b"license")
    root = tmp_path / "桌面 GUI"
    (root / "_runtime").mkdir(parents=True)
    bundle._gui_launcher(wheel, root)
    helper = root / "_runtime/MATCSG-Askpass.exe"
    assert helper.read_bytes().startswith(b"gui-stub#!<launcher_dir>\\pythonw.exe -I -B\r\nPK")
    with ZipFile(helper) as contents:
        assert contents.read("__main__.py") == (bundle.ROOT / "desktop/windows_askpass.py").read_bytes()
    exe = root / "MATCSG.exe"
    assert exe.read_bytes().startswith(b"gui-stub#!<launcher_dir>\\_runtime\\pythonw.exe -I -B\r\nPK")
    assert (root / "_runtime/distlib-LICENSE.txt").read_bytes() == b"license"
    assert (root / "_runtime/_matcsg_splash.py").read_bytes() == (
        bundle.ROOT / "desktop/_matcsg_splash.py"
    ).read_bytes()
    with ZipFile(exe) as contents:
        assert contents.namelist() == ["__main__.py"]
        assert contents.read("__main__.py") == (bundle.ROOT / "desktop/windows_entry.py").read_bytes()


def test_precompile_rejects_another_interpreter(tmp_path, monkeypatch):
    """Never distribute a cache produced by the Linux build environment's incompatible Python."""
    monkeypatch.setattr(bundle, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setenv("MATCSG_PYTHON314", sys.executable)
    (tmp_path / "sample.py").write_text("value = 5\n")
    with ZipFile(tmp_path / "python314.zip", "w") as stdlib:
        stdlib.writestr("os.pyc", b"wrong magic")
    with pytest.raises(ValueError, match="matching CPython 3.14"):
        bundle._precompile(tmp_path)


def test_wheel_only_omits_named_console_script(tmp_path):
    wheel = tmp_path / "package.whl"
    skip = "bottle-0.13.5.data/scripts/bottle.py"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(skip, b"cli")
        archive.writestr("bottle.py", b"module")
    bundle._unpack(wheel, tmp_path / "ok", skip_script=skip)
    assert (tmp_path / "ok/bottle.py").read_bytes() == b"module"
    assert not (tmp_path / "ok" / skip).exists()
    with ZipFile(wheel, "a") as archive:
        archive.writestr("bottle-0.13.5.data/scripts/other.py", b"other")
    with pytest.raises(ValueError, match="flat site-packages"):
        bundle._unpack(wheel, tmp_path / "bad", skip_script=skip)


def test_assets_reject_previous_build(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "ROOT", tmp_path)
    source = tmp_path / "client/src/matcsg_client/static"
    source.mkdir(parents=True)
    for name in ("index.html", "crystal.svg", "crystal.ico", "THIRD_PARTY_NOTICES.txt"):
        (source / name).write_text(name)
    static = shutil.copytree(source, tmp_path / "released")
    bundle._check_assets(static)
    extra = static / "previous.js"
    extra.write_bytes(b"old")
    with pytest.raises(ValueError, match="Unexpected or missing"):
        bundle._check_assets(static)
    extra.unlink()
    (static / "crystal.ico").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Stale client wheel"):
        bundle._check_assets(static)
    (static / "crystal.ico").unlink()
    with pytest.raises(ValueError, match="Missing frontend assets"):
        bundle._check_assets(static)


def test_offline_tutorials_include_local_previews(tmp_path):
    """The desktop and browser archives share the same offline documentation."""
    bundle._documentation(tmp_path)
    zh = (tmp_path / "workbench.zh-CN.md").read_text(encoding="utf-8")
    en = (tmp_path / "workbench.md").read_text(encoding="utf-8")
    changes = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    for suffix, guide in ((".zh-CN", zh), ("", en)):
        controls = f"generation-controls{suffix}.md"
        assert f"({controls})" in guide
        assert f"({controls})" in changes
        setup = f"generator-installation{suffix}.md"
        assert f"({setup})" in guide and f"({setup})" in changes
        tutorial = (tmp_path / setup).read_text(encoding="utf-8")
        assert "https://huggingface.co/microsoft/mattergen/tree/main/checkpoints" in tutorial
        assert "releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip" in tutorial
        assert "/home/" not in tutorial
        previews = (
            ("partial-zh", "install-zh", "advanced-zh", "repairs-zh", "inventory-zh")
            if suffix
            else (
                "crystalflow-en",
                "supplement-en",
            )
        )
        for preview in previews:
            image = f"images/workbench-project-{preview}.png"
            assert f"({image})" in tutorial
            assert (tmp_path / image).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        params = (tmp_path / controls).read_text(encoding="utf-8")
        assert "../examples/generators/" not in params
        language = "zh" if suffix else "en"
        for form in ("band-gaps", "pressure", "rocksalt"):
            image = f"images/workbench-{form}-{language}.png"
            assert f"({image})" in params
            assert (tmp_path / image).read_bytes().startswith(b"\x89PNG")
        examples = tmp_path / "examples/generators"
        assert (examples / "pyxtal-rocksalt.yaml").is_file()
        assert (examples / "mattergen/band-gaps.csv").is_file()
        assert (examples / "crystalflow/pressures.csv").is_file()
        assert len(list(examples.glob("*/*-tasks.yaml"))) == 13
        name = f"automatic-computing{suffix}.md"
        assert f"({name})" in guide
        assert f"](workbench{suffix}.md#" in changes
        assert f"]({name}" in changes
        assert f"](docs/workbench{suffix}.md" not in changes
        assert f"](docs/{name}" not in changes
        automatic = (tmp_path / name).read_text(encoding="utf-8")
        assert f"(workbench{suffix}.md)" in automatic
        assert "--auto-optimize" in automatic and "--calibration-time 600" in automatic
    for preview, guide in (
        ("zh", zh),
        ("dark-zh", zh),
        ("en", en),
        ("dark-zh", en),
        ("resources-zh", zh),
        ("resources-en", en),
        ("slurm-defaults-zh", zh),
        ("slurm-check-zh", zh),
        ("slurm-experiment-zh", zh),
        ("slurm-mobile-en", en),
        ("parameters-zh", zh),
        ("parameters-en", en),
        ("generation-zh", zh),
        ("symmetry-en", en),
        ("tcsp-files-zh", zh),
        ("tcsp-overrides-zh", zh),
        ("project-partial-zh", zh),
        ("project-crystalflow-en", en),
        ("shared-profiles-zh", zh),
        ("shared-profiles-en", en),
        ("shared-pressure-zh", zh),
        ("project-advanced-zh", zh),
        ("project-install-zh", zh),
        ("project-supplement-en", en),
    ):
        path = f"images/workbench-{preview}.png"
        assert f"({path})" in guide
        assert (tmp_path / path).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert "(CHANGELOG.md)" in zh and (tmp_path / "CHANGELOG.md").is_file()


def test_companion_wheels_and_build_identity(tmp_path, monkeypatch):
    """Distribute only the two matching wheels, with a separate checksum manifest."""
    monkeypatch.setattr(bundle, "ROOT", tmp_path)
    project = tmp_path / "external/generators"
    project.mkdir(parents=True)
    target = tmp_path / "desktop"
    target.mkdir()
    (tmp_path / "other.whl").write_bytes(b"other")
    for path, name in ((tmp_path, "matcsg"), (project, "matcsg-generators")):
        (path / "pyproject.toml").write_text(f'[project]\nname="{name}"\nversion="1.0"\n')
    bundle._companion_wheels(target, tmp_path)
    assert not (target / "Linux-Core").exists()
    for name in ("matcsg", "matcsg_generators"):
        (tmp_path / f"{name}-1.0-py3-none-any.whl").write_bytes(name.encode())
    bundle._companion_wheels(target, tmp_path)
    core = target / "Linux-Core"
    assert len(list(core.glob("*.whl"))) == 2
    assert (core / "SHA256SUMS").read_text().splitlines() == [
        f"{bundle.sha256(file)}  {file.name}" for file in sorted(core.glob("*.whl"))
    ]
    member = tarfile.TarInfo("MATCSG")
    member.uid = member.gid = 123
    member.uname = member.gname = "builder"
    entry = bundle._portable_member(member)
    assert entry.uid == entry.gid == 0
    assert entry.uname == entry.gname == ""


@pytest.mark.parametrize("url", ["http://pypi.org/foo", "https://pypi.org.example/foo", "https://pypi.org@other/"])
def test_desktop_fetch_pins_origin(url):
    with pytest.raises(ValueError, match="Unexpected package URL"):
        fetch._download(url, "pypi.org")


def test_invalid_download_never_replaces_a_cache_entry(tmp_path, monkeypatch):
    """The offline builder and the network fetcher both enforce the artifact digest."""
    digest = hashlib.sha256(b"verified").hexdigest()
    lock = tmp_path / "windows-desktop-cp314-amd64.txt"
    lock.write_text(f"example==1 --hash=sha256:{digest}\n")
    monkeypatch.setattr(fetch, "LOCK", lock)
    monkeypatch.setattr(bundle, "LOCKS", tmp_path)
    item = {
        "filename": "example.whl",
        "url": "https://files.pythonhosted.org/example.whl",
        "digests": {"sha256": digest},
        "yanked": False,
    }

    def download(url, domain):
        if domain == "pypi.org":
            return json.dumps({"urls": [item]}).encode()
        assert url == item["url"]
        return b"unverified"

    monkeypatch.setattr(fetch, "_download", download)
    target = tmp_path / "example.whl"
    target.write_bytes(b"old")
    with pytest.raises(ValueError, match="Wrong SHA-256"):
        fetch.fetch(tmp_path)
    assert target.read_bytes() == b"old"
    with pytest.raises(ValueError, match="Missing or changed"):
        bundle._desktop(tmp_path / "output", tmp_path)
    item["yanked"] = True
    with pytest.raises(ValueError, match="withdrawn"):
        fetch.fetch(tmp_path)


def test_release_manifest_excludes_unrelated_archives(tmp_path):
    """A previous build, an unrelated download and a foreign wheel stay outside the new release."""
    wheel = bundle._wheel(tmp_path, bundle.ROOT / "client")
    linux = tmp_path / f"MATCSG-{bundle.CLIENT_VERSION}-linux-x86_64.tar.gz"
    for file in (
        wheel,
        linux,
        tmp_path / "MATCSG-0.0.1-linux-x86_64.tar.gz",
        tmp_path / "old.whl",
        tmp_path / "dl.zip",
    ):
        file.write_bytes(b"test")
    bundle._checksums(tmp_path, release=True)
    assert (tmp_path / "SHA256SUMS").read_text().splitlines() == [
        f"{bundle.sha256(file)}  {file.name}" for file in (linux, wheel)
    ]
