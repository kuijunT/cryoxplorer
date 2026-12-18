"""Named experiment storage, reconnection and read-only file access."""

import base64
import os
from pathlib import Path
from uuid import uuid4

import pytest

from cryoxplorer.agent import manager
from cryoxplorer.agent.resources import Resources
from cryoxplorer.agent.service import Agent
from cryoxplorer.store import write_json


@pytest.fixture
def agent(tmp_path, fake_ap, monkeypatch):
    buildcell = tmp_path / "buildcell"
    buildcell.touch(mode=0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setattr(manager, "launch", lambda *args: None)
    return Agent(Resources(tmp_path / "工作区", history=(tmp_path / "archive",)))


def _request(**extra):
    return {
        "id": uuid4().hex,
        "settings": {
            "name": "硅 试验",
            "formulas": ["Si"],
            "options": {"num_structures": 2},
            "relaxation": {},
        },
        **extra,
    }


def _submit(agent, data):
    plan = agent.handle("validate", data)
    return agent.handle("create", {**data, "preview": plan["preview"]})


def _drive(agent, tmp_path):
    drive = tmp_path / "科研 数据"
    drive.mkdir(mode=0o700)
    assert agent.handle("storage_check", {"path": str(drive), "new_root": True})["writable"]
    assert not agent.resources.workspace.exists()
    agent.handle("storage_authorize", {"path": str(drive), "confirmed": True})
    return drive


def test_default_folder_and_duplicate_names(agent):
    data = _request()
    uid = data["id"]
    folder = agent.resources.workspace / f"硅 试验-{uid[:8]}"
    preview = agent.handle("validate", data)
    assert preview["experiment_dir"] == str(folder)
    assert not agent.resources.workspace.exists()
    entry = _submit(agent, data)
    assert entry["run_dir"] == str(folder / "runs" / uid)
    assert entry["output_dir"] == str(folder / "outputs" / uid)
    assert (folder / ".cryoxplorer" / uid / "entry.json").is_file()
    assert agent.handle("create", {**data, "preview": preview["preview"]}) == entry
    assert _submit(agent, _request(storage=""))["experiment_dir"] != str(folder)
    assert len(Agent(agent.resources).handle("list", {})) == 2


def test_drive_and_reconnect(agent, tmp_path):
    drive = _drive(agent, tmp_path)
    workspace = agent.resources.workspace
    new = Agent(Resources(workspace))
    assert [item["path"] for item in new.handle("storage_roots", {})] == [str(workspace), str(drive)]
    project = drive / "课题 A"
    new.handle("storage_mkdir", {"path": str(drive), "name": project.name})
    assert new.handle("storage_browse", {"path": str(drive)})["items"] == [project.name]
    data = _request(storage=str(project))
    preview = new.handle("validate", data)
    assert not list(project.iterdir())
    with pytest.raises(ValueError, match="expired"):
        new.handle("create", {**data, "storage": "", "preview": preview["preview"]})
    entry = _submit(new, data)
    assert Path(entry["experiment_dir"]).parent == project
    assert Agent(agent.resources).handle("list", {}) == [entry]
    with pytest.raises(ValueError):
        new.handle("validate", _request(storage=entry["run_dir"]))
    moved = drive.rename(tmp_path / "detached")
    drive.mkdir()
    with pytest.raises((OSError, ValueError)):
        new.handle("validate", _request(storage=str(drive)))
    report = new.handle("list", {"report": True})
    assert report["skipped"][0]["id"] == data["id"] and not report["entries"]
    assert not list(drive.iterdir())
    drive.rmdir()
    moved.rename(drive)
    assert new.handle("list", {}) == [entry]


def test_shared_drive_identity_is_portable_but_rejects_other_exports(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from cryoxplorer.agent import storage

    # Linux can assign a different device number to the same NFS mount on a compute node.
    mounts = (
        b"1 0 0:51 / /home rw shared:399 - nfs4 server:/home rw\n"
        b"2 0 0:46 / /home rw - nfs4 server:/home rw\n"
        b"3 0 0:50 / /home rw - nfs4 server:/different rw\n"
    )
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: mounts if p == Path("/proc/self/mountinfo") else read(p))
    parent = tmp_path / "storage"
    parent.mkdir()
    device = 51
    monkeypatch.setattr(storage, "_private", lambda path: SimpleNamespace(st_dev=device, st_ino=83))
    first = storage.directory_identity(parent)
    device = 46
    assert storage.directory_identity(parent) == first
    device = 50
    assert storage.directory_identity(parent) != first


def test_storage_guards(agent, tmp_path):
    for name in ("untrusted", "archive", "shared"):
        (tmp_path / name).mkdir()
    (tmp_path / "shared").chmod(0o777)
    (tmp_path / "link").symlink_to(tmp_path / "untrusted")
    for path in (tmp_path / "archive", tmp_path / "shared", tmp_path / "link", Path.home(), Path("/")):
        with pytest.raises((OSError, ValueError)):
            agent.handle("storage_authorize", {"path": str(path), "confirmed": True})
    with pytest.raises(ValueError):
        agent.handle("storage_authorize", {"path": str(tmp_path / "untrusted")})
    for path in ("../escape", str(tmp_path / "untrusted"), "runs", ".cryoxplorer", "missing", "~other"):
        with pytest.raises((OSError, ValueError)):
            agent.handle("validate", _request(storage=path))
    for name in ("..", "foo/bar", ".ssh", "outputs", "bad\nname"):
        with pytest.raises(ValueError):
            agent.handle("storage_mkdir", {"path": "", "name": name})


def test_legacy_location(agent):
    from cryoxplorer.agent import planning
    from cryoxplorer.agent.service import _registration
    from cryoxplorer.store import read_run
    from cryoxplorer.workflow import create_run

    data = _request()
    uid = data["id"]
    root = create_run(planning.request(agent.resources, uid, data["settings"]))
    entry = _registration(uid, root, read_run(root), settings=data["settings"])
    entry.pop("output_dir", None)
    write_json(agent.resources.control(uid) / "entry.json", entry)
    item = agent.handle("list", {})[0]
    assert item["run_dir"] == str(root)
    assert item["output_dir"] == str(agent.resources.workspace / "outputs" / uid)
    assert not item.get("experiment_dir")
    assert agent.handle("files", {"id": uid, "section": "run"})["path"] == str(root)


def test_files_are_scoped_paginated_and_read_only(agent):
    entry = _submit(agent, _request())
    uid = entry["id"]
    root = Path(entry["run_dir"])
    output = Path(entry["output_dir"]) / "Si" / "generation"
    output.mkdir(parents=True)
    for i in range(105):
        (output / f"{i:03d}.cell").write_text("硅\n")
    (output / "link.cell").symlink_to(root / "run.json")
    os.mkfifo(output / "pipe.cell")
    (output / ".secret").write_bytes(b"hidden")
    (output / "alias").symlink_to(root)
    args = {"id": uid, "section": "outputs", "path": "Si/generation"}
    page = agent.handle("files", args)
    last = agent.handle("files", {**args, "after": page["next"]})
    assert len(page["items"]) == 100 and len(last["items"]) == 5 and not last["next"]
    assert [x["name"] for x in page["items"] + last["items"]] == [f"{i:03d}.cell" for i in range(105)]
    for unsafe in ("link.cell", "pipe.cell", ".secret", "../run.json", "alias/run.json"):
        with pytest.raises((OSError, ValueError)):
            agent.handle("file_read", {**args, "path": f"Si/generation/{unsafe}"})
    for path in ("/etc/passwd", "../other", str(root / "run.json"), "NaCl", "Si/relax/ase/foreign"):
        with pytest.raises((OSError, ValueError)):
            agent.handle("files", {**args, "path": path})
    file = {**args, "path": "Si/generation/000.cell"}
    assert agent.handle("file_preview", file)["text"] == "硅\n"
    chunk = agent.handle("file_read", file)
    assert base64.b64decode(chunk["data"]) == "硅\n".encode()
    (output / "000.cell").write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        agent.handle("file_read", {**file, "version": chunk["version"], "offset": 1})


def test_preflight_binds_project_identity_and_avoids_existing_paths(agent):
    parent = Path(agent.handle("storage_mkdir", {"name": "项目", "path": ""})["path"])
    data = _request(storage=parent.name)
    data["settings"]["name"] = "../Si %A/%a " + "中" * 120
    preview = agent.handle("validate", data)
    folder = Path(preview["experiment_dir"])
    assert folder.parent == parent and "%" not in folder.name and len(folder.name.encode()) <= 255
    parent.rename(parent.with_name("old"))
    parent.mkdir()
    with pytest.raises(ValueError, match="expired"):
        agent.handle("create", {**data, "preview": preview["preview"]})
    assert not folder.exists()
    folder.mkdir()
    (folder / "original").write_text("keep")
    with pytest.raises(FileExistsError):
        agent.handle("validate", data)
    assert (folder / "original").read_text() == "keep"


@pytest.mark.parametrize("interrupted", ["run", "entry"])
def test_interrupted_create_is_recoverable_without_second_launch(agent, monkeypatch, interrupted):
    from cryoxplorer.agent import service

    data = _request()
    data["preview"] = agent.handle("validate", data)["preview"]
    launches = []
    monkeypatch.setattr(manager, "launch", lambda *args: launches.append(args))

    def full(*args, **kwargs):
        raise OSError("Disk full")

    with monkeypatch.context() as disk:
        disk.setattr(service, "create_run" if interrupted == "run" else "write_json", full)
        with pytest.raises(OSError, match="Disk full"):
            agent.handle("create", data)
    with pytest.raises(ValueError, match="different inputs"):
        agent.handle("create", {**data, "storage": "other"})
    assert not launches
    restored = Agent(agent.resources)
    entry = restored.handle("create", data)
    assert restored.handle("create", data) == entry
    assert len(launches) == 1
    assert len(list(agent.resources.workspace.glob("*/runs/*/run.json"))) == 1


def test_failed_pointer_write_releases_only_the_empty_reservation(agent, tmp_path, monkeypatch):
    from cryoxplorer.agent import storage

    drive = _drive(agent, tmp_path)
    data = _request(storage=str(drive))
    plan = agent.handle("validate", data)
    folder = Path(plan["experiment_dir"])
    data["preview"] = plan["preview"]

    def full(*args):
        raise OSError("Index disk full")

    with monkeypatch.context() as disk:
        disk.setattr(storage, "write_json", full)
        with pytest.raises(OSError, match="Index disk full"):
            agent.handle("create", data)
    assert not folder.exists()
    assert Agent(agent.resources).handle("create", data)["experiment_dir"] == str(folder)


def test_folder_pages_exclude_reserved_history_and_symbolic_links(agent):
    work = agent.resources.workspace
    work.mkdir()
    for n in range(102):
        (work / f"项目 {n:03d}").mkdir()
    (work / "data").symlink_to(work / "项目 000")
    (work / "runs").mkdir()
    (work / "existing experiment" / ".cryoxplorer").mkdir(parents=True)
    (work / "archive").mkdir()
    viewer = Agent(Resources(work, history=(work / "archive",)))
    first = viewer.handle("storage_browse", {"path": ""})
    last = viewer.handle("storage_browse", {"path": "", "after": first["next"]})
    assert first["items"] == [f"项目 {n:03d}" for n in range(100)]
    assert last["items"] == ["项目 100", "项目 101"] and last["next"] is None
    for folder in ("archive", "data", "existing experiment", "runs"):
        with pytest.raises((OSError, ValueError)):
            viewer.handle("storage_mkdir", {"path": folder, "name": "not created"})
        assert not (work / folder / "not created").exists()


def test_shared_probe_requires_marker_on_the_node_and_cleans_it(agent, monkeypatch):
    import json
    from types import SimpleNamespace

    from cryoxplorer.agent import probe

    monkeypatch.delenv("SLURM_JOB_GPUS", raising=False)
    monkeypatch.setattr(probe.shutil, "which", lambda tool: "/bin/" + tool)
    monkeypatch.setattr(
        Resources, "capabilities", lambda _: dict.fromkeys(["python", "core", "cpus", "models", "tools", "packages"])
    )
    markers = []

    def run(command, **kwargs):
        assert "--cpus-per-task=1" in command and "--time=00:01:00" in command
        request = json.loads(kwargs["input"])
        marker = Path(request["storage"]["marker"])
        assert marker.parent == agent.resources.workspace and marker.is_file()
        if markers:
            request["storage"]["token"] = "different"
        markers.append(marker)
        return SimpleNamespace(returncode=0, stdout=json.dumps(probe.inspect_node(request)))

    monkeypatch.setattr(probe.subprocess, "run", run)
    for expected in (True, False):
        report = agent.handle("probe", {"slurm": {}, "storage": ""})
        assert report["storage"]["shared"] is expected and not markers[-1].exists()
    assert not (agent.resources.workspace / "runs").exists()


def test_file_limits_and_scope_across_experiments(agent):
    from cryoxplorer.agent.files import CHUNK_BYTES, PREVIEW_BYTES

    first = _submit(agent, _request())
    second = _submit(agent, _request())
    assert first["experiment_dir"] != second["experiment_dir"]
    data = {"id": first["id"], "section": "run"}
    root = Path(first["run_dir"])
    other = Path(second["run_dir"])
    task = root / "Si"
    task.mkdir()
    (task / "other").symlink_to(other)
    os.link(other / "run.json", task / "alias.json")
    for name in ("Si/other/run.json", "Si/alias.json", "Si//run.json", ".locks/mode.json", "../run.json"):
        with pytest.raises((OSError, ValueError)):
            agent.handle("file_read", {**data, "path": name})
    with pytest.raises(PermissionError):
        agent.handle("file_read", {**data, "section": "management", "path": "entry.json"})
    assert agent.handle("files", {**data, "path": "Si"})["items"] == []
    content = b"a" * CHUNK_BYTES + b"trailing bytes"
    (task / "worker.log").write_bytes(content)
    log = {**data, "path": "Si/worker.log"}
    preview = agent.handle("file_preview", log)
    assert len(preview["text"]) == PREVIEW_BYTES and preview["truncated"]
    one = agent.handle("file_read", log)
    two = agent.handle("file_read", {**log, "offset": CHUNK_BYTES, "version": one["version"]})
    assert base64.b64decode(one["data"]) + base64.b64decode(two["data"]) == content
    for offset in (-1, True, len(content) + 1):
        with pytest.raises(ValueError, match="offset"):
            agent.handle("file_read", {**log, "offset": offset, "version": one["version"]})


def test_file_view_on_read_only_shared_history(agent, result_store):
    from cryoxplorer.store import read_run

    root = result_store()
    raw = read_run(root)
    output = Path(raw["spec"]["output_dir"])
    agent = Agent(Resources(agent.resources.workspace, history=(root, output)))
    key = {"id": uuid4().hex}
    agent.handle("import", {**key, "path": str(root)})
    info = agent.handle("files", key)
    assert info["experiment_dir"] is None and info["output_dir"] == str(output)
    folder = output / "Si/relax" / raw["spec"]["relaxation"]["backend"]
    (folder / "unrelated").mkdir(parents=True)
    owned = folder / raw["run_id"]
    owned.mkdir(exist_ok=True)
    (owned / "summary.json").write_text("{}")
    ref = {**key, "section": "outputs", "path": str(folder.relative_to(output))}
    assert [item["name"] for item in agent.handle("files", ref)["items"]] == [raw["run_id"]]
    with pytest.raises(PermissionError):
        agent.handle("files", {**ref, "path": ref["path"] + "/unrelated"})
