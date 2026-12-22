"""Guarded removal of individually registered workbench directories on Linux.

The audit record lives outside the experiment. Detach it first, so a retry can
only finish cleaning the same inode, never a replacement at the display path.
"""

import json
import os
import secrets
import stat
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from uuid import uuid4

from cryoxplorer.agent import manager, registrations, storage
from cryoxplorer.agent.generators import profile_resources
from cryoxplorer.agent.planning import fingerprint
from cryoxplorer.agent.resources import Resources, check_files, identifier
from cryoxplorer.locking import file_lock, lock_is_held
from cryoxplorer.optimization import trials
from cryoxplorer.optimization.planning import unit_lock, units_for
from cryoxplorer.slurm.status import status
from cryoxplorer.store import now, write_json

_TERMINAL = {"DONE", "STOPPED", "FAILED"}
_FINAL_JOBS = {
    "CANCELLED",
    "COMPLETED",
    "FAILED",
    "NODE_FAIL",
    "OUT_OF_MEMORY",
    "TIMEOUT",
    "BOOT_FAIL",
    "DEADLINE",
    "PREEMPTED",
    "REVOKED",
}
_PREVIEW_SECONDS = 120
_OPEN_DIR = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW


def _timestamp() -> int:
    return int(time.time())


def registry_lock(site: Resources, *, shared: bool):
    """Exclude new dependants while checking a source and renaming it."""
    lock = storage.prepare_index(site) / "experiments.lock"
    check_files(lock)
    return file_lock(lock, blocking=False, shared=shared)


def _load(path: Path) -> dict:
    check_files(path)
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Invalid experiment record")
    return value


def _save(path: Path, record: dict) -> None:
    """Persist the operation before exposing a changed filesystem name."""
    write_json(path, record)
    with storage.directory_fd(path.parent, read=True) as fd:
        os.fsync(fd)


def _references(value, base: Path) -> bool:
    """Check frozen replay inputs, registered resources and imported run paths."""
    if isinstance(value, dict):
        return any(_references(k, base) or _references(v, base) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_references(v, base) for v in value)
    if isinstance(value, (str, Path)) and str(value).startswith(("/", "~/")) and "\0" not in str(value):
        path = Path(value).expanduser()
        return path.is_relative_to(base) or path.resolve().is_relative_to(base)
    return False


def _check_trials(site: Resources, base: Path) -> None:
    """A queued or active calibration may still be reading a replay library."""
    folder = site.workspace / ".cryoxplorer" / "calibrations"
    if not folder.exists():
        return
    for item in folder.iterdir():
        trial = trials.location(site.workspace, item.name)
        definition = trial / "definition.json"
        if not definition.exists() or not _references(trials.read(definition), base):
            continue
        state = trials.read(trial / "state.json")
        lock = trial / "worker.lock"
        check_files(lock)
        if (
            state.get("id") != item.name
            or state.get("status") not in trials.TERMINAL
            or lock_is_held(lock, shared=True)
        ):
            raise RuntimeError(f"Calibration {item.name} still depends on this experiment")


def _independent(agent, uid: str, base: Path) -> None:
    site = registrations.merged(agent.site)
    if _references((site.models, site.profiles, site.references, site.history), base):
        raise RuntimeError("A shared model, reference, profile or history root uses this directory")
    for name, profile in agent.site.profiles.items():
        try:
            paths = profile_resources(profile)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise RuntimeError(f"Cannot verify the resources of profile {name}") from error
        if _references(paths, base):
            raise RuntimeError(f"Generation profile {name} uses this directory")
    _check_trials(site, base)
    index = site.workspace / ".cryoxplorer"
    blocked = []
    for folder in index.iterdir():
        if folder.name == uid or not ((folder / "entry.json").exists() or (folder / "location.json").exists()):
            continue
        # A detached dependency no longer uses its source. A prepared but
        # unrenamed one remains protected until its own deletion is resumed.
        audit = folder / "purge.json"
        if audit.exists() and _load(audit)["phase"] in {"detached", "empty", "removed"}:
            continue
        try:
            _, other, _, run = agent._run(identifier(folder.name))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise RuntimeError(f"Cannot verify dependencies of experiment {folder.name}") from error
        if (other["settings"] or {}).get("replay") == uid or _references((other, run["spec"]), base):
            blocked.append(f"{other['name']} ({folder.name})")
    if blocked:
        raise RuntimeError("Dependent experiments: " + ", ".join(blocked))


def execution_pending(cache: dict) -> bool:
    """Report unresolved workers or jobs even when the progress targets are met."""
    jobs = cache.get("jobs")
    if cache.get("unresolved"):
        return True
    return jobs is not None and (bool(jobs.errors) or any(state not in _FINAL_JOBS for state in jobs.states.values()))


def _idle(control: Path, root: Path, entry: dict, spec: dict, locks: ExitStack) -> None:
    """Check all submissions including old arrays, never using the UI's scheduler cache."""
    if manager.alive(control):
        raise RuntimeError("A supervisor is still active")
    for lock in (control / "operation.lock", control / "alive.lock", root / ".locks/submission.lock"):
        check_files(lock)
        locks.enter_context(file_lock(lock, blocking=False))
    for marker in control.glob("request-*.json"):
        if _load(marker).get("result") != "accepted":
            raise RuntimeError(f"Unconfirmed control request: {marker.stem}")
    direct = entry["settings"].get("slurm") is None
    submissions = list((root / "submissions").glob("*.json"))
    if direct == bool(submissions):
        raise RuntimeError("Cannot verify scheduler submissions")
    if direct:
        process = control / "process.json"
        if not process.exists() or not manager.finished(_load(process)):
            raise RuntimeError("Direct process is active or its state is unknown")
    cache = {}
    observed = status(root, per_unit=True, scheduler_cache=cache)
    jobs = cache["jobs"]
    if execution_pending(cache):
        raise RuntimeError("Scheduler query incomplete or workers are still active")
    units = units_for(spec)
    for file in submissions:
        submission = _load(file)
        job_id = submission["job_id"]
        indices = submission["indices"]
        offset = submission["offset"]
        if not isinstance(indices, list) or not indices or type(offset) is not int or offset < 0:
            raise RuntimeError("Unknown scheduler submission")
        for index in indices:
            if type(index) is not int or not offset <= index < len(units):
                raise RuntimeError("Unknown scheduler array index")
            slot = f"{job_id}_{index - offset}"
            if jobs.states.get(slot) not in _FINAL_JOBS:
                raise RuntimeError(f"Unknown scheduler job {slot}")
    for unit, row in zip(units, observed["tasks"], strict=True):
        if row["status"] not in _TERMINAL or (not direct and not row.get("job_id")):
            raise RuntimeError("A task is active or its state is unknown")
        name = entry["systems"][unit["system"]]
        if direct:
            directory = root / name
            if "part" in unit:
                directory = directory / "parts" / str(unit["part"])
            if _load(directory / "progress.json").get("status") not in _TERMINAL:
                raise RuntimeError("Direct task state is not terminal")
        locks.enter_context(file_lock(unit_lock(root, name, unit), blocking=False))


def _mount(fd: int) -> str:
    """Also detect bind mounts that share their parent's device number."""
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return line.split()[1]
    raise PermissionError("Cannot establish mount ownership")


def _tree(fd: int, mount: str, *, remove: bool = False, uid: str = "", depth: int = 0) -> None:
    """Walk the pinned private tree without following links or crossing mounts."""
    if _mount(fd) != mount:
        raise PermissionError("A mounted directory is not part of this experiment")
    with os.scandir(fd) as entries:
        for child in entries:
            name = child.name
            info = child.stat(follow_symlinks=False)
            directory = stat.S_ISDIR(info.st_mode)
            if info.st_uid != os.getuid() or (directory and info.st_mode & 0o022):
                raise PermissionError("The experiment contains a shared directory or foreign files")
            if depth == 0 and (not directory or name not in {"runs", "outputs", ".cryoxplorer"}):
                raise PermissionError("Unexpected items in the experiment directory")
            if depth == 1 and (not directory or name != uid):
                raise PermissionError("The experiment directory contains shared data")
            if directory:
                nested = os.open(name, _OPEN_DIR, dir_fd=fd)
                try:
                    if not os.path.samestat(os.fstat(nested), info):
                        raise PermissionError("A directory changed during verification")
                    _tree(nested, mount, remove=remove, uid=uid, depth=depth + 1)
                finally:
                    os.close(nested)
                if remove:
                    os.rmdir(name, dir_fd=fd)
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise PermissionError("Symbolic links, shared files and special files prevent deletion")
            else:
                # A file bind mount can share st_dev with the source directory.
                pinned = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    if _mount(pinned) != mount or not os.path.samestat(info, os.fstat(pinned)):
                        raise PermissionError("A mounted or replaced file prevents deletion")
                finally:
                    os.close(pinned)
                if remove:
                    os.unlink(name, dir_fd=fd)


def _clear(fd: int, mount: str, uid: str) -> None:
    _tree(fd, mount, remove=True, uid=uid)


@contextmanager
def _pinned(parent: int, name: str, identity: list[int]):
    """Only open the inode that was reserved at creation."""
    fd = os.open(name, _OPEN_DIR, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if storage._identity(info) != identity or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("Experiment directory identity changed")
        yield fd
    finally:
        os.close(fd)


def _result(record: dict) -> dict:
    return {k: record[k] for k in ("id", "config_hash", "request_id", "directory", "name", "state")}


def _target(agent, registry: Path, data: dict, audit: dict) -> dict:
    """Reconstruct the target exclusively from the agent's registration."""
    pointer = registry / "location.json"
    if not pointer.is_file():
        raise PermissionError("Only independently managed workbench experiments can be deleted")
    original = _load(pointer)
    uid = data["id"]
    if original["id"] != uid or original["config_hash"] != data["config_hash"]:
        raise ValueError("Experiment identity changed")
    if audit:
        if any(audit.get(k) != v for k, v in original.items()):
            raise ValueError("Experiment registration changed")
        return audit
    _, entry, _, _ = agent._run(uid)
    if (
        entry["imported"]
        or entry.get("experiment_dir") != original["directory"]
        or entry["name"] != entry["settings"]["name"]
        or entry["config_hash"] != original["config_hash"]
        or entry["registration"] != original["registration"]
    ):
        raise PermissionError("Cannot establish exclusive ownership of this experiment")
    return {**original, "name": entry["name"], "request_id": uuid4().hex, "phase": "prepared", "state": "preview"}


def _confirm(record: dict, data: dict, preview: dict) -> None:
    """Bind the exact name, server-issued nonce and registration to this short-lived preview."""
    if preview["expires"] <= _timestamp():
        raise ValueError("Deletion preview expired. Verify the experiment again.")
    if (
        data["request_id"] != record["request_id"]
        or data["name"] != record["name"]
        or preview["binding"] != fingerprint(record)
        or not secrets.compare_digest(preview["token_hash"], fingerprint(data["token"]))
    ):
        raise ValueError("Check the name and request a fresh deletion preview")


def _detached(record: dict) -> str:
    return ".cryox-purge-" + identifier(record["request_id"])


def _verify(agent, record: dict, base: Path, parent: int, locks: ExitStack) -> bool:
    """Validate live tasks before detaching. A detached retry is bound to the original inode."""
    uid = record["id"]
    hidden = _detached(record)
    try:
        os.stat(hidden, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        if record["phase"] == "empty":
            return True
        if record["phase"] != "prepared":
            raise PermissionError("Detached directory is missing. Verify the storage mount.")
        with _pinned(parent, base.name, record["identity"]) as fd:
            _tree(fd, _mount(parent), uid=uid)
        control, entry, root, run = agent._run(uid)
        if (
            entry["imported"]
            or entry.get("experiment_dir") != str(base)
            or entry["registration"] != record["registration"]
            or entry["config_hash"] != record["config_hash"]
            or entry["name"] != record["name"]
            or entry["settings"]["name"] != record["name"]
        ):
            raise PermissionError("Experiment registration changed")
        _idle(control, root, entry, run["spec"], locks)
        _independent(agent, uid, base)
        return False
    if record["state"] == "preview":
        raise PermissionError("Deletion destination already exists")
    with _pinned(parent, hidden, record["identity"]) as fd:
        _tree(fd, _mount(parent), uid=uid)
    _independent(agent, uid, base.parent / hidden)
    return True


def _finish(parent: int, record: dict, audit: Path) -> None:
    """Persist the empty state before the final rmdir, including on network filesystems."""
    name = _detached(record)
    if record["phase"] != "empty":
        with _pinned(parent, name, record["identity"]) as fd:
            _clear(fd, _mount(parent), record["id"])
            os.fsync(fd)
        record.update(phase="empty")
        _save(audit, record)
    try:
        with _pinned(parent, name, record["identity"]) as fd:
            if os.listdir(fd):
                raise PermissionError("New files appeared during permanent deletion")
    except FileNotFoundError:
        pass  # The empty state was persisted but the final acknowledgement was lost.
    else:
        os.rmdir(name, dir_fd=parent)
    os.fsync(parent)
    record.update(phase="removed", state="deleted", finished=now())
    _save(audit, record)


def _operate(agent, registry: Path, op: str, data: dict) -> dict:
    audit = registry / "purge.json"
    ticket = registry / "purge-preview.json"
    check_files(audit, ticket)
    previous = _load(audit) if audit.exists() else {}
    if previous and (
        previous["id"] != data["id"]
        or previous["config_hash"] != data["config_hash"]
        or data.get("request_id", previous["request_id"]) != previous["request_id"]
    ):
        raise ValueError("Deletion request does not match the experiment")
    if op == "purge_status":
        if previous:
            return _result(previous)
        # Invalidate any unconsumed ticket before allowing a local restoration.
        if data.get("request_id") and ticket.exists() and _load(ticket)["request_id"] == data["request_id"]:
            ticket.unlink()
        return {**data, "state": "not_started"}
    if previous.get("state") == "deleted":
        if op == "purge" and data["name"] == previous["name"]:
            return _result(previous)
        raise ValueError("This experiment was already deleted. Check deletion status.")
    record = _target(agent, registry, data, previous)
    if op == "purge":
        preview = _load(ticket)
        if not previous:
            record["request_id"] = preview["request_id"]
        _confirm(record, data, preview)
    base = Path(record["directory"])
    if base.name != storage.experiment_name(record["name"], record["id"]):
        raise PermissionError("Unexpected experiment directory")
    folder = storage.parent_directory(agent.site, str(base.parent))
    with storage.directory_fd(folder, read=True) as parent:
        with registry_lock(agent.site, shared=False), ExitStack() as locks:
            detached = _verify(agent, record, base, parent, locks)
            if op == "purge_preview":
                token = secrets.token_hex(32)
                expires = _timestamp() + _PREVIEW_SECONDS
                _save(
                    ticket,
                    {
                        "request_id": record["request_id"],
                        "token_hash": fingerprint(token),
                        "binding": fingerprint(record),
                        "expires": expires,
                    },
                )
                return {**_result(record), "token": token, "expires": expires}
            _confirm(record, data, _load(ticket))
            record.setdefault("started", now())
            record.update(state="deleting", updated=now(), executions=record.get("executions", 0) + 1)
            _save(audit, record)
            if not detached:
                with _pinned(parent, base.name, record["identity"]):
                    os.rename(base.name, _detached(record), src_dir_fd=parent, dst_dir_fd=parent)
                    os.fsync(parent)
            if record["phase"] == "prepared":
                record.update(phase="detached")
                _save(audit, record)
        # Release worker and registry locks before a potentially long cleanup.
        _finish(parent, record, audit)
    return _result(record)


def handle(agent, op: str, data: dict) -> dict:
    """Serve an authenticated, single-ID confirmation. No client path is accepted."""
    fields = {"id", "config_hash"}
    if op == "purge":
        fields.update(("name", "token", "request_id"))
    elif op == "purge_status" and "request_id" in data:
        fields.add("request_id")
    if set(data) != fields or not all(isinstance(value, str) for value in data.values()):
        raise ValueError("Unexpected permanent deletion fields")
    if "request_id" in data:
        identifier(data["request_id"])
    registry = agent.site.registration(data["id"])
    storage.directory_identity(registry)
    lock = registry / "registration.lock"
    check_files(lock)
    with file_lock(lock, blocking=False):
        try:
            return _operate(agent, registry, op, data)
        except (OSError, ValueError, RuntimeError) as error:
            audit = registry / "purge.json"
            if op == "purge" and audit.is_file():
                current = _load(audit)
                if current["state"] == "deleting" and current["request_id"] == data["request_id"]:
                    current.update(state="failed", updated=now(), error=type(error).__name__)
                    _save(audit, current)
            raise
