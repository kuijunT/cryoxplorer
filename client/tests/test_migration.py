"""Exercise explicit, non-destructive migration from prior workbench data."""

import json
import os

import pytest
from matcsg_client.launcher import main
from matcsg_client.migration import migrate
from matcsg_client.settings import Preferences


@pytest.fixture
def directories(tmp_path):
    old = tmp_path / "CryoXplorer"
    old.mkdir(mode=0o700)
    uid = "a" * 32
    host = {
        "kind": "ssh",
        "name": "Lab",
        "id": uid,
        "host": "user@cluster",
        "port": 2222,
        "defaults": {"execution": "slurm", "slurm": {"account": "lab"}},
        "directory": "/old/installation",
        "session": "private",
    }
    (old / "environments.json").write_text(json.dumps({uid: host}))
    (old / "settings.json").write_text(
        json.dumps({"environment": uid, "theme": "dark", "language": "en", "token": "private", "auto_connect": True})
    )
    template = {"name": "Si", "options": {"num_structures": 3}, "formulas": ["Si"], "relaxation": {}}
    (old / "templates.json").write_text(json.dumps({"Test": template}))
    (old / "cache.sqlite3").write_bytes(b"do not migrate")
    return old, tmp_path / "MATCSG"


def test_preview_and_apply(directories, capsys):
    source, destination = directories
    original = {p: p.read_bytes() for p in source.iterdir()}
    argv = ["--migrate-from", str(source), "--data-dir", str(destination)]
    main(argv)
    assert "Preview only" in capsys.readouterr().out
    assert not destination.exists()
    main([*argv, "--apply"])
    assert set(p.name for p in destination.iterdir()) == {"settings.json", "templates.json", "environments.json"}
    assert all("private" not in p.read_text() for p in destination.iterdir())
    prefs = Preferences(destination)
    assert prefs.templates["Test"]["formulas"] == ["Si"]
    assert prefs.settings["theme"] == "dark" and not prefs.settings["auto_connect"]
    host = prefs.environments[prefs.settings["environment"]]
    assert host["host"] == "user@cluster" and host["port"] == 2222
    assert host["defaults"]["slurm"] == {"account": "lab"} and "directory" not in host
    assert original == {p: p.read_bytes() for p in source.iterdir()}
    with pytest.raises(FileExistsError):
        migrate(source, destination, apply=True)


def test_last_conflict_prevents_all_copies(directories):
    source, destination = directories
    destination.mkdir()
    existing = destination / "templates.json"
    existing.write_text("{}")
    with pytest.raises(FileExistsError):
        migrate(source, destination, apply=True)
    assert list(destination.iterdir()) == [existing] and existing.read_text() == "{}"


@pytest.mark.parametrize("bad", ["settings.json", "templates.json", "environments.json"])
def test_invalid_preferences_are_not_partially_imported(directories, bad):
    source, destination = directories
    (source / bad).write_text('{"bad": "private"}')
    with pytest.raises(ValueError) as exc:
        migrate(source, destination, apply=True)
    assert "private" not in str(exc.value)
    assert not destination.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX ownership and link checks")
def test_unsafe_sources_and_destinations(directories):
    source, destination = directories
    with pytest.raises(ValueError):
        migrate(source, source / "nested", apply=True)
    source.chmod(0o777)
    with pytest.raises(PermissionError):
        migrate(source, destination)
    source.chmod(0o700)
    (source / "templates.json").unlink()
    (source / "templates.json").symlink_to(source / "settings.json")
    with pytest.raises(ValueError, match="links"):
        migrate(source, destination, apply=True)
    assert not destination.exists()
    destination.symlink_to(source, target_is_directory=True)
    with pytest.raises(ValueError, match="links"):
        migrate(source, destination)
