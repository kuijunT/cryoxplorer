"""Release synchronization preserves third-party versions and historical evidence."""

import json
from pathlib import Path

import pytest
from scripts.sync_version import synchronize


def test_checkout_is_synchronized():
    assert not synchronize(Path(__file__).resolve().parents[2], write=False)


def test_release_update_is_explicit_and_idempotent(tmp_path):
    for directory in ("client", "external/generators", "frontend", "docs/validation"):
        (tmp_path / directory).mkdir(parents=True)
    for project in ("client", "external/generators"):
        (tmp_path / project / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    root = tmp_path / "pyproject.toml"
    root.write_text('[project]\nversion = "1.3.0"\n')
    package = {"version": "1.2.3"}
    (tmp_path / "frontend/package.json").write_text(json.dumps(package))
    lock = tmp_path / "frontend/package-lock.json"
    lock.write_text(json.dumps({**package, "packages": {"": package, "node_modules/example": package}}))
    readme = tmp_path / "README.md"
    text = "MATCSG 1.2.3 matcsg_client-1.2.3-py3-none-any.whl matcsg==0.2.0+workbench.10 ckpt-v1.2.3"
    readme.write_text(text)
    history = tmp_path / "docs/validation/previous.md"
    history.write_text(text)
    stale = synchronize(tmp_path, write=False)
    assert len(stale) == 5 and readme.read_text() == text
    assert synchronize(tmp_path, write=True) == stale
    assert not synchronize(tmp_path, write=False)
    assert history.read_text() == text
    assert readme.read_text() == "MATCSG 1.3.0 matcsg_client-1.3.0-py3-none-any.whl matcsg==1.3.0 ckpt-v1.2.3"
    assert json.loads(lock.read_text())["packages"]["node_modules/example"] == package
    root.write_text('[project]\nversion = "1.3.0+preview"\n')
    with pytest.raises(ValueError, match="MAJOR"):
        synchronize(tmp_path, write=True)
