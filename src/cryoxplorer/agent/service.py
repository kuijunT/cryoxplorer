"""Stateful workbench operations built on immutable CryoXplorer runs."""

import json
import os
import pwd
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from cryoxplorer.agent import artifacts, manager, planning, registrations, removal, stages, storage
from cryoxplorer.agent.resources import Resources, check_files, confined, identifier
from cryoxplorer.identity import execution_ids
from cryoxplorer.locking import file_lock
from cryoxplorer.optimization import trials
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


def _generation_method(spec: dict) -> dict[str, str]:
    """Recover a single generation mode from a frozen run without rewriting historical records."""
    tasks = spec.get("tasks")
    if tasks:
        modes = {task.get("generation_mode") for task in tasks.values()}
        mode = next(iter(modes)) if len(modes) == 1 else None
        return {"generation_mode": mode} if isinstance(mode, str) and mode else {}
    if spec.get("generator") == "crystalflow" and spec.get("generator_config", {}).get("predict_types") is False:
        return {"generation_mode": "formula"}
    return {}


def _registration(uid: str, root: Path, run: dict, *, settings=None, name=None) -> dict:
    spec = run["spec"]
    limit = attempt_limit(spec)
    return {
        "id": uid,
        "module": "structure",
        "run_id": component(run["run_id"]),
        "run_dir": str(root),
        "output_dir": spec["output_dir"],
        "name": settings["name"] if settings is not None else name,
        "imported": settings is None,
        "settings": settings,
        "created": run.get("created_at", now()),
        "config_hash": run["config_hash"],
        "software": run.get("software", {}),
        "mode": spec["mode"],
        "generator": spec.get("generator", "unknown"),
        **_generation_method(spec),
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
        self.site = resources
        self.resources = resources
        self.scheduler_cache = {}
        self.settling = {}

    def _registration(self, uid):
        """Resolve the registered run without loading replay inputs or querying Slurm."""
        control = self.resources.control(uid)
        path = control / "entry.json"
        check_files(path)
        entry = json.loads(path.read_text())
        if entry["id"] != uid:
            raise ValueError("Registration no longer matches this run")
        base = control.parent.parent
        root = Path(entry["run_dir"])
        if entry["imported"]:
            if base != self.resources.workspace:
                raise ValueError("Invalid imported run location")
            self.resources.check_path(root)
        elif root != base / "runs" / uid or entry["run_id"] != uid:
            raise PermissionError("Not a managed run")
        return control, entry, root

    def _run(self, uid):
        control, entry, root = self._registration(uid)
        base = control.parent.parent
        check_files(root / "run.json")
        run = read_run(root)
        output = Path(run["spec"]["output_dir"])
        if entry["imported"]:
            self.resources.check_path(output)
        elif confined(output, (base,)) != base / "outputs" / uid:
            raise PermissionError("Invalid managed output directory")
        if (
            entry["config_hash"] != run["config_hash"]
            or entry["run_id"] != run["run_id"]
            or entry["systems"] != execution_ids(run["spec"])
        ):
            raise ValueError("Registration no longer matches this run")
        entry.update(_generation_method(run["spec"]))
        entry["output_dir"] = str(output)
        if base != self.resources.workspace:
            entry["experiment_dir"] = str(base)
        return control, entry, root, run

    def _plan(self, uid, settings, parent="", *, reserved=None, cpu_budget=None):
        if not isinstance(settings, dict):
            raise ValueError("Expected experiment settings")
        folder = reserved or storage.destination(self.resources, parent, settings.get("name", ""), uid)
        source = None
        if settings.get("replay"):
            self._require_available(settings["replay"])
            control, _, root, prior = self._run(settings["replay"])
            formulas = settings.get("formulas")
            if not isinstance(formulas, list) or not formulas or not all(isinstance(f, str) for f in formulas):
                raise ValueError("Select the formulas to replay")
            if settings.get("stage"):
                source = stages.check_stage(control, prior, settings["stage"], formulas)
            else:
                source = stages.check_library(root, prior, formulas)
        request = planning.request(replace(self.resources, workspace=folder), uid, settings, source)
        if request.optimization:
            scheduler = planning.scheduler(settings["slurm"]) if settings.get("slurm") is not None else None
            request = trials.attach(self.resources.workspace, request, scheduler)
        checked = planning.preview(self.resources, request, settings, cpu_budget=cpu_budget)
        checked["experiment_dir"] = str(folder)
        if folder.parent != self.resources.workspace:
            checked["parent_identity"] = storage.directory_identity(folder.parent)
            checked["preview"] = planning.fingerprint([checked["preview"], checked["parent_identity"]])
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
        budget = entry.get("resources") or {}
        if not entry["imported"] and budget.get("calibration_id"):
            observed["calibration_cost"] = trials.charge(
                self.site.workspace, budget["calibration_id"], budget["calibration_cost"]
            )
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
        if active or removal.execution_pending(cache):
            observed["execution_pending"] = True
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
        if "generation_mode" in entry:
            observed["generation_mode"] = entry["generation_mode"]
        return {**observed, "status": state, "updated": now()}

    def _prepare_managed(self, uid, data, signature, registry, control):
        """Retry a reserved but unpublished run only for an identical request."""
        settings = data["settings"]
        reserved = None
        if control != registry:
            location = json.loads((registry / "location.json").read_text())
            if location["registration"] != signature:
                raise ValueError("Request ID was already used for different inputs")
            reserved = control.parent.parent
            control.mkdir(mode=0o700, parents=True, exist_ok=True)
            root = reserved / "runs" / uid
            if root.exists():
                check_files(root / "run.json")
                run = read_run(root)
                if (
                    run["run_id"] != uid
                    or run["config_hash"] != location["config_hash"]
                    or confined(Path(run["spec"]["output_dir"]), (reserved,)) != reserved / "outputs" / uid
                ):
                    raise ValueError("Interrupted registration no longer matches the run")
                if self.resources.slurm_only and settings.get("slurm") is None:
                    raise PermissionError("Direct execution is disabled")
                return control, root, location["attempts"]

        request, checked = self._plan(
            uid, settings, data.get("storage", ""), reserved=reserved, cpu_budget=data.get("cpu_budget")
        )
        if data["preview"] != checked["preview"]:
            raise ValueError("Preview expired or configuration changed. Validate again.")
        if reserved is None:
            control = storage.reserve(self.resources, uid, checked, signature)
        root = create_run(request, expected_hash=checked["config_hash"])
        return control, root, checked["attempts"]

    def _register(self, uid, data, importing):
        """Serialize by ID across all drives, including retries after a disconnected submit."""
        storage.prepare_index(self.resources)
        registry = self.resources.registration(uid)
        registry.mkdir(mode=0o700, exist_ok=True)
        lock = registry / "registration.lock"
        check_files(lock)
        signature = planning.fingerprint(data)
        with file_lock(lock, blocking=False):
            if (registry / "purge.json").exists():
                raise ValueError("This experiment ID is reserved by a permanent deletion")
            control = self.resources.control(uid)
            path = control / "entry.json"
            check_files(path)
            if path.exists():
                _, entry, _, _ = self._run(uid)
                if entry["registration"] != signature:
                    raise ValueError("Request ID was already used for different inputs")
                return entry
            if importing:
                if control != registry:
                    raise ValueError("Request ID already reserved for a managed experiment")
                root = self.resources.check_path(Path(data["path"]).expanduser())
                check_files(root / "run.json")
                run = read_run(root)
                self.resources.check_path(Path(run["spec"]["output_dir"]))
                entry = _registration(uid, root, run, name=data.get("name") or root.name)
            else:
                control, root, attempts = self._prepare_managed(uid, data, signature, registry, control)
                run = read_run(root)
                entry = _registration(uid, root, run, settings=data["settings"])
                entry["resources"] = planning.resource_plan(run["spec"], data["settings"], data.get("cpu_budget"))
                entry["attempts"] = attempts
                entry["experiment_dir"] = str(control.parent.parent)
            entry["registration"] = signature
            check_files(control / "entry.json", control / "operation.lock")
            with file_lock(control / "operation.lock", blocking=False):
                write_json(control / "entry.json", entry)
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

    def _require_available(self, uid: str) -> None:
        """Keep interrupted removals closed to new requests, including before rename."""
        if (self.site.registration(uid) / "purge.json").exists():
            raise ValueError("This experiment ID is reserved by a permanent deletion")

    def handle(self, op: str, data: dict):
        """Dispatch a fixed set of operations. No caller-supplied executable or shell."""
        if op in {"purge_preview", "purge", "purge_status"}:
            return removal.handle(self, op, data)
        if op in {
            "create",
            "import",
            "resume",
            "stop",
            "stage",
            "calibration_start",
            "registration_save",
            "storage_authorize",
            "export",
            "usage",
        }:
            # New consumers of a source and writes to its tree must not race detachment.
            with removal.registry_lock(self.site, shared=True):
                return self._dispatch(op, data)
        return self._dispatch(op, data)

    def _dispatch(self, op: str, data: dict):
        if op in {"registrations", "registration_discover", "registration_preview", "registration_save"}:
            return registrations.handle(self.site, op, data)
        if op in {"check", "generators", "diagnostics", "probe", "validate", "create", "calibration_start"}:
            target = data.get("settings") or data.get("target") or data
            selected = target.get("profile") if isinstance(target, dict) else None
            self.resources = registrations.merged(self.site, discover=op == "generators", selected=selected)
        if op == "pyxtal_symmetry":
            from cryoxplorer.generation.crystal_controls import symmetry_options

            return symmetry_options(data.get("space_group"), data.get("hall_number"))
        if op == "generators":
            from cryoxplorer.agent.generators import catalog

            return catalog(self.resources)
        if op == "diagnostics":
            from cryoxplorer.agent.diagnostics import inspect_environment

            return inspect_environment(self.resources, data)
        if op == "check":
            return self.resources.capabilities()
        if op == "slurm_resources":
            from cryoxplorer.agent.slurm_resources import discover_slurm

            if data:
                raise ValueError("Slurm discovery does not accept arguments")
            return discover_slurm()
        if op == "node":
            from cryoxplorer.agent.node import snapshot

            return snapshot(self.resources.workspace)
        if op == "formulas":
            return planning.formula_report(data["formulas"])
        if op.startswith("storage_"):
            return storage.handle(self.resources, op, data)
        if op == "probe":
            from cryoxplorer.agent.probe import probe

            return probe(self.resources, data["slurm"], data.get("storage"), data.get("target"))
        if op == "list":
            index = self.resources.workspace / ".cryoxplorer"
            if contains_symlink(index):
                raise ValueError("Unsafe registration index")
            entries = []
            skipped = []
            entries_by_id = {
                path.parent.name for name in ("entry.json", "location.json") for path in index.glob(f"*/{name}")
            }
            for registered in sorted(entries_by_id):
                try:
                    if (index / registered / "purge.json").exists():
                        continue
                    entries.append(self._run(registered)[1])
                except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                    if not data.get("report"):
                        raise
                    skipped.append({"id": registered, "reason": type(error).__name__})
            return {"entries": entries, "skipped": skipped} if data.get("report") else entries
        uid = identifier(data["id"])
        if op == "calibration_start":
            settings = data["settings"]
            request, _ = self._plan(uid, settings, data.get("storage", ""), cpu_budget=data.get("cpu_budget"))
            scheduler = planning.scheduler(settings["slurm"]) if settings.get("slurm") is not None else None
            storage.prepare_index(self.resources)
            return trials.start(
                self.resources.workspace,
                uid,
                request,
                data.get("seconds", 600),
                scheduler=scheduler,
                reuse=data.get("reuse", True),
            )
        if op == "calibration_status":
            return trials.status(self.resources.workspace, uid)
        if op == "calibration_cancel":
            return trials.cancel(self.resources.workspace, uid)
        if op == "calibration_results":
            offset = data.get("offset", 0)
            if type(offset) is not int or offset < 0:
                raise ValueError("Expected a nonnegative trial result offset")
            result = trials.status(self.resources.workspace, uid, results=True)
            entries = list(result.pop("results").items())
            return {**result, "results": dict(entries[offset : offset + 100]), "more": offset + 100 < len(entries)}
        if op == "validate":
            checked = self._plan(uid, data["settings"], data.get("storage", ""), cpu_budget=data.get("cpu_budget"))[1]
            checked.pop("parent_identity", None)
            return checked
        if op in {"create", "import"}:
            return self._register(uid, data, op == "import")
        self._require_available(uid)
        if op == "first_ready":
            _, entry, root = self._registration(uid)
            if entry["imported"] or not (entry.get("resources") or {}).get("automatic"):
                return {"ready": False}
            # This is only a wake-up hint. The records page verifies the actual commit.
            marker = root / ".first.json"
            check_files(marker)
            return {"ready": marker.is_file()}
        control, entry, root, run = self._run(uid)
        if op in {"files", "file_preview", "file_read", "file_structure"}:
            from cryoxplorer.agent.files import access

            return access(control, entry, root, run, op, data)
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
