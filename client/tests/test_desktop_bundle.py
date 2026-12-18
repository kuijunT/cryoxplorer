"""Test offline Windows bundle construction without executing an external binary."""

import hashlib
import json
import shutil
import sys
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
    exe = root / "CryoXplorer.exe"
    assert exe.read_bytes().startswith(b"gui-stub#!<launcher_dir>\\_runtime\\pythonw.exe -I -B\r\nPK")
    assert (root / "_runtime/distlib-LICENSE.txt").read_bytes() == b"license"
    assert (root / "_runtime/_cryox_splash.py").read_bytes() == (bundle.ROOT / "desktop/_cryox_splash.py").read_bytes()
    with ZipFile(exe) as contents:
        assert contents.namelist() == ["__main__.py"]
        assert contents.read("__main__.py") == (bundle.ROOT / "desktop/windows_entry.py").read_bytes()


def test_precompile_rejects_another_interpreter(tmp_path, monkeypatch):
    """Never distribute a cache produced by the Linux build environment's incompatible Python."""
    monkeypatch.setattr(bundle, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setenv("CRYOX_PYTHON314", sys.executable)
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
    source = tmp_path / "client/src/cryox_client/static"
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
    for suffix, guide in ((".zh-CN", zh), ("", en)):
        name = f"automatic-computing{suffix}.md"
        assert f"({name})" in guide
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
    ):
        path = f"images/workbench-{preview}.png"
        assert f"({path})" in guide
        assert (tmp_path / path).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert "(CHANGELOG.md)" in zh and (tmp_path / "CHANGELOG.md").is_file()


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
