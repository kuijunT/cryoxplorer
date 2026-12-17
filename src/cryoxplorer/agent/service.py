"""Stateful workbench operations built on immutable CryoXplorer runs."""

import json
import os
import pwd
import subprocess
import time
from pathlib import Path

from cryoxplorer.agent import artifacts, manager, planning, stages
from cryoxplorer.agent.resources import Resources, check_files, identifier
from cryoxplorer.identity import execution_ids
from cryoxplorer.locking import file_lock
from cryoxplorer.paths import contains_symlink
from cryoxplorer.slurm.status import status
from cryoxplorer.store import attempt_limit, component, now, read_run, write_json
from cryoxplorer.workflow import create_run


def _state(rows, active=False):
    states = {row["status"] for row in rows}
    if states == {"DONE"}:
        return "DONE"
    if active or "RUNNING" in states:
        return "RUNNING"
    for state in ("UNKNOWN", "PENDING", "FAILED", "STOPPED"):
        if state in states:
            return state
    return "UNKNOWN"


def _registration(uid: str, root: Path, run: dict, *, settings=None, name=None) -> dict:
    spec = run["spec"]
    limit = attempt_limit(spec)
    return {
        "id": uid,
        "run_id": component(run["run_id"]),
        "run_dir": str(root),
        "name": settings["name"] if settings is not None else name,
        "imported": settings is None,
        "settings": settings,
        "created": run.get("created_at", now()),
        "config_hash": run["config_hash"],
        "software": run.get("software", {}),
        "mode": spec["mode"],
        "generator": spec.get("generator", "unknown"),
        "model_hashes": list(spec.get("model_hashes", {}).values()),
        "backend": None if spec["mode"] == "generate" else spec["relaxation"]["backend"],
        "pressure": spec["relaxation"].get("pressure_gpa"),
        "systems": execution_ids(spec),
        "attempts": limit * len(execution_ids(spec)) if limit else None,
        "task_run": "tasks" in spec,
    }


class Agent:
    """One JSON-lines session. Disk records remain authoritative across reconnects."""

    def __init__(self, resources: Resources):
        self.resources = resources
        self.scheduler_cache = {}
        self.settling = {}

    def _run(self, uid):
        control = self.resources.control(uid)
        path = control / "entry.json"
        check_files(path)
        entry = json.loads(path.read_text())
        root = self.resources.check_path(Path(entry["run_dir"]))
        check_files(root / "run.json")
        run = read_run(root)
        self.resources.check_path(Path(run["spec"]["output_dir"]))
        if (
            entry["id"] != uid
            or entry["config_hash"] != run["config_hash"]
            or entry["run_id"] != run["run_id"]
            or entry["systems"] != execution_ids(run["spec"])
        ):
            raise ValueError("Registration no longer matches this run")
        if not entry["imported"] and (root != self.resources.workspace / "runs" / uid or run["run_id"] != uid):
            raise PermissionError("Not a managed run")
        return control, entry, root, run

    def _plan(self, uid, settings):
        if not isinstance(settings, dict):
            raise ValueError("Expected experiment settings")
        source = None
        if settings.get("replay"):
            control, _, root, prior = self._run(settings["replay"])
            formulas = settings.get("formulas")
            if not isinstance(formulas, list) or not formulas or not all(isinstance(f, str) for f in formulas):
                raise ValueError("Select the formulas to replay")
            if settings.get("stage"):
                source = stages.check_stage(control, prior, settings["stage"], formulas)
            else:
                source = stages.check_library(root, prior, formulas)
        request = planning.request(self.resources, uid, settings, source)
        checked = planning.preview(self.resources, request, settings)
        return request, checked

    def _status(self, uid, control, entry, root):
        for folder in (root / ".locks", root / "submissions"):
            if contains_symlink(folder):
                raise ValueError("Unsafe scheduler or lock directory")
        for key in entry["systems"]:
            check_files(root / key / "progress.json", root / ".locks" / f"{key}.lock")
        check_files(*(root / "submissions").glob("*.json"))
        cache = self.scheduler_cache.setdefault(uid, {})
        if not entry["imported"] and entry["settings"].get("slurm") is not None:
            cache["accounting_user"] = pwd.getpwuid(os.getuid()).pw_name
        observed = status(root, scheduler_cache=cache)
        # NFS can cache a missing progress file beyond the end of a short array
        # task. Keep refreshing for a bounded interval before allowing a retry.
        for row in observed["tasks"]:
            if row.get("reason") == "scheduler_completed" and row.get("job_id"):
                first = self.settling.setdefault((uid, row["job_id"]), time.monotonic())
                if time.monotonic() - first < 60:
                    row.update(status="UNKNOWN", reason="awaiting_checkpoint")
            if row.get("reason") in {"scheduler_failed", "scheduler_out_of_memory", "scheduler_node_fail"}:
                row["status"] = "FAILED"
        direct = not entry["imported"] and entry["settings"].get("slurm") is None
        active = direct and manager.alive(control)
        state = _state(observed["tasks"], active)
        if direct and not active and state not in {"RUNNING", "DONE"}:
            process = control / "process.json"
            check_files(process)
            outcome = json.loads(process.read_text())["status"] if process.is_file() else "FAILED"
            if outcome in {"STOPPED", "FAILED"}:
                state = outcome
            elif state == "PENDING" or outcome == "RUNNING":
                state = "STOPPED"
        if (
            not entry["imported"]
            and not direct
            and state == "PENDING"
            and not any(task.get("job_id") and task["status"] == "PENDING" for task in observed["tasks"])
        ):
            state = "FAILED"
        return {**observed, "status": state, "updated": now()}

    def _register(self, uid, data, importing):
        control = self.resources.control(uid)
        self.resources.workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
        control.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_files(control / "operation.lock", control / "entry.json")
        path = control / "entry.json"
        with file_lock(control / "operation.lock", blocking=False):
            if path.exists():
                _, entry, _, _ = self._run(uid)
                if entry["registration"] != planning.fingerprint(data):
                    raise ValueError("Request ID was already used for different inputs")
                return entry
            if importing:
                root = self.resources.check_path(Path(data["path"]).expanduser())
                check_files(root / "run.json")
                run = read_run(root)
                self.resources.check_path(Path(run["spec"]["output_dir"]))
                entry = _registration(uid, root, run, name=data.get("name") or root.name)
            else:
                settings = data["settings"]
                request, checked = self._plan(uid, settings)
                if data["preview"] != checked["preview"]:
                    raise ValueError("Preview expired or configuration changed. Validate again.")
                root = create_run(request, expected_hash=checked["config_hash"])
                entry = _registration(uid, root, read_run(root), settings=settings)
                entry["attempts"] = checked["attempts"]
            entry["registration"] = planning.fingerprint(data)
            write_json(path, entry)
            manager.event(
                control,
                "import" if importing else "create",
                config_hash=entry["config_hash"],
                run_id=entry["run_id"],
                request_id=uid,
                software=entry["software"] if not importing else {},
            )
            if not importing:
                self._action("start", control, root, entry, uid)
            return entry

    def _action(self, op, control, root, entry, request_id):
        if entry["imported"]:
            raise PermissionError("Historical runs are read-only")
        marker = control / f"request-{identifier(request_id)}.json"
        check_files(marker)
        if marker.exists():
            result = json.loads(marker.read_text())
            if result["action"] != op or result["result"] != "accepted":
                raise RuntimeError("Check status before issuing a fresh control request")
            return result
        settings = entry["settings"]
        if op == "resume":
            self.scheduler_cache.pop(entry["id"], None)
            state = self._status(entry["id"], control, entry, root)
            if state["status"] not in {"STOPPED", "FAILED"} or manager.alive(control):
                raise RuntimeError("Resume requires a stopped or failed run without active jobs")
            if self.resources.slurm_only and settings.get("slurm") is None:
                raise PermissionError("Direct execution is disabled")
        response = {"action": op, "request_id": request_id, "result": "pending"}
        write_json(marker, response)
        manager.event(control, **response)
        try:
            if op == "stop":
                manager.stop(control, root, settings)
            else:
                manager.launch(control, root, settings, self.resources.systemd)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
            manager.event(control, op, request_id=request_id, result="error")
            raise
        response["result"] = "accepted"
        write_json(marker, response)
        manager.event(control, **response)
        self.scheduler_cache.pop(entry["id"], None)
        return response

    def handle(self, op: str, data: dict):
        """Dispatch a fixed set of operations. No caller-supplied executable or shell."""
        if op == "check":
            return self.resources.capabilities()
        if op == "node":
            from cryoxplorer.agent.node import snapshot

            return snapshot(self.resources.workspace)
        if op == "formulas":
            return planning.formula_report(data["formulas"])
        if op == "probe":
            from cryoxplorer.agent.probe import probe

            return probe(self.resources, data["slurm"])
        if op == "list":
            index = self.resources.workspace / ".cryoxplorer"
            if contains_symlink(index):
                raise ValueError("Unsafe registration index")
            entries = []
            skipped = []
            for path in sorted(index.glob("*/entry.json")):
                try:
                    entries.append(self._run(path.parent.name)[1])
                except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                    if not data.get("report"):
                        raise
                    skipped.append({"id": path.parent.name, "reason": type(error).__name__})
            return {"entries": entries, "skipped": skipped} if data.get("report") else entries
        uid = identifier(data["id"])
        if op == "validate":
            return self._plan(uid, data["settings"])[1]
        if op in {"create", "import"}:
            return self._register(uid, data, op == "import")
        control, entry, root, run = self._run(uid)
        if op == "status":
            return self._status(uid, control, entry, root)
        if op == "usage":
            from cryoxplorer.agent.usage import read_usage

            cache = self.scheduler_cache.setdefault(uid, {})
            if not entry["imported"] and entry["settings"].get("slurm") is not None:
                if "jobs" not in cache or time.monotonic() - cache["queried_at"] >= 10:
                    self._status(uid, control, entry, root)
            return read_usage(control, root, entry, data, cache)
        if op in {"stop", "resume"}:
            check_files(control / "operation.lock")
            with file_lock(control / "operation.lock", blocking=False):
                return self._action(op, control, root, entry, data["request_id"])
        if op == "records":
            return artifacts.records(root, run, data.get("cursor", {}))
        if op == "logs":
            return artifacts.logs(root, run, control, data["task"], data["kind"], data.get("offset"))
        if op == "structure":
            return artifacts.structure(root, run, data["pick"], data.get("frame"))
        if op == "trajectory":
            return artifacts.trajectory(root, run, data["pick"])
        if op == "export":
            batch = artifacts.export_rows(root, run, data["items"], data["formats"])
            manager.event(control, "export", count=len(batch), request_id=identifier(data["request_id"]))
            return batch
        if op == "compare":
            reference = self.resources.references[data["reference"]] if data.get("reference") else None
            if reference is not None:
                check_files(reference)
            return artifacts.compare(root, run, data["items"], reference)
        if op == "stage":
            check_files(control / "operation.lock")
            with file_lock(control / "operation.lock", blocking=False):
                result = stages.freeze(control, root, run, data["items"])
                manager.event(control, "stage", stage=result["stage"], count=result["count"])
                return result
        raise ValueError("Unknown operation")
