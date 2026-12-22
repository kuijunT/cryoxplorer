"""Coordinate experiment registrations, connection lifetimes and incremental indexing."""

import csv
import io
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cryox_client import demo, usage
from cryox_client.cache import Index, resources
from cryox_client.connections import Session
from cryox_client.settings import Diagnostics, Preferences


def read_formulas(text: str):
    """Read quoted CSV, preserving formula strings for authoritative normalization on Linux."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    if not reader.fieldnames or reader.fieldnames.count("formula") != 1:
        raise ValueError("CSV requires exactly one formula column")
    rows = []
    for number, row in enumerate(reader, 2):
        if not (row.get("formula") or "").strip() or None in row:
            raise ValueError(f"Invalid CSV row {number}")
        rows.append(row["formula"].strip())
    if not rows:
        raise ValueError("No chemical formulas in CSV")
    return rows


def pick(row):
    return {k: row[k] for k in ("task", "attempt", "checksum")}


class Workbench:
    """An independent single-user workspace for the installed client."""

    def __init__(self, root: Path):
        self.preferences = Preferences(root)
        self.index = Index(root / "cache.sqlite3")
        self.diagnostics = Diagnostics(root)
        self.desktop_ssh = False
        self.sessions = {}
        self.capabilities = {}
        self._slurm_lock = threading.Lock()
        self._slurm_cache: tuple[str, dict, float, dict] | None = None
        self.guard = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="index")
        self.tasks = {}
        self.controlling: set[str] = set()
        self.usage_locks = {}
        self.purge_previews = {}
        self.offline = {}
        self.closing = threading.Event()

    def interrupt_desktop(self):
        """Release pending SSH reads before the local server waits for requests to finish."""
        if self.desktop_ssh:
            self.closing.set()
            for session in self.sessions.copy().values():
                session.interrupt()

    def close(self):
        self.interrupt_desktop()
        self.closing.set()
        self.pool.shutdown(wait=True, cancel_futures=True)
        for session in self.sessions.values():
            session.close()
        self.diagnostics.handler.close()

    def session(self, environment):
        """Return the sole transport for this profile without opening it."""
        with self.guard:
            if self.closing.is_set():
                raise ConnectionError("The workbench is closing")
            if environment not in self.sessions:
                self.sessions[environment] = Session(
                    self.preferences.environments[environment], desktop_ssh=self.desktop_ssh
                )
            return self.sessions[environment]

    def call(self, environment, op, data, *, login=None):
        session = self.session(environment)
        try:
            reply = session.call(op, data, login=login) if login else session.call(op, data)
        except (OSError, ValueError, RuntimeError) as error:
            if isinstance(error, OSError):
                self.offline[environment] = str(error)
            self.diagnostics.log(op, environment, data.get("id"), error)
            raise
        self.offline.pop(environment, None)
        if op not in {"status", "records", "logs", "structure", "node", "usage", "file_read", "storage_check"}:
            self.diagnostics.log(op, environment, data.get("id"))
        return reply

    def check(self, environment, *, restart=False, directory=None, direct_agent=False, login=None):
        """Reuse the probe connection when selecting an existing remote environment."""
        self._slurm_cache = None
        if (
            direct_agent
            and self.preferences.environments[environment]["kind"] != "ssh"
            or directory is not None
            and environment == "demo"
        ):
            raise ValueError("Select an SSH environment")
        if environment == "demo":
            with self.guard:
                demo.samples(self.index)
            return demo.capabilities()
        data = {"restart": restart}
        if directory is not None:
            if direct_agent:
                raise ValueError("Choose either discovery or the default agent")
            data = {"directory": directory}
        elif direct_agent:
            data["direct_agent"] = True
        result = self.call(environment, "check", data, login=login) if login else self.call(environment, "check", data)
        if directory is not None or direct_agent:
            self.preferences.configure(environment, directory=directory or "")
        self.capabilities[environment] = result
        return result

    def discover(self, environment, *, login=None):
        """Only an explicit user action may establish a new SSH connection."""
        config = self.preferences.environments[environment]
        if config["kind"] == "local":
            # Cancelling local discovery must leave the live Agent connected.
            probe = Session(config)
            try:
                return probe.call("discover", {})
            finally:
                probe.close()
        self.capabilities.pop(environment, None)
        return self.call(environment, "discover", {}, login=login) if login else self.call(environment, "discover", {})

    def node(self, environment):
        """Read the login host, including when discovery has not found an agent yet."""
        if environment == "demo":
            return demo.node()
        capabilities = self.capabilities.get(environment)
        if capabilities is not None and "node_resources" not in capabilities.get("features", []):
            raise ValueError("Upgrade the Linux core to 0.2.0+workbench.2 for node resources")
        return self.call(environment, "node", {})

    def require_feature(self, environment, feature):
        """Do not silently submit to an older agent that would ignore a storage selection."""
        if environment == "demo":
            raise ValueError("Simulated experiments have no computing filesystem")
        if feature not in self.capabilities.get(environment, {}).get("features", []):
            raise ValueError("Reconnect or upgrade the Linux core to use this feature")

    def slurm_resources(self, environment: str, *, refresh: bool = False) -> dict:
        """Share a five-minute snapshot within the current verified connection only."""
        self.require_feature(environment, "slurm_resources")
        caps = self.capabilities[environment]
        with self._slurm_lock:
            cached = self._slurm_cache
            if (
                not refresh
                and cached
                and cached[0] == environment
                and cached[1] is caps
                and time.monotonic() < cached[2]
            ):
                return cached[3]
            self._slurm_cache = None
            result = self.call(environment, "slurm_resources", {})
            if caps is not self.capabilities.get(environment):
                raise ValueError("The connection changed during Slurm discovery")
            self._slurm_cache = (environment, caps, time.monotonic() + 300, result)
            return result

    def _remember_slurm(self, environment: str, options: dict) -> None:
        """Keep a local preference write failure distinct from a failed submission."""
        try:
            self.preferences.remember_slurm(environment, options)
        except (OSError, ValueError) as error:
            self.diagnostics.log("remember_slurm", environment, error=error)

    def probe(self, environment: str, data: dict) -> dict:
        """Remember confirmed node checks only after allocation and required checks succeed."""
        result = self.call(environment, "probe", data)
        if not isinstance(result, dict) or not result.get("job"):
            return result
        options = data["slurm"]
        requested = 0
        for flag in options.get("gres", "").split(","):
            if flag.partition(":")[0] == "gpu":
                match = re.fullmatch(r"gpu(?::[^,:]+)?:([1-9][0-9]*)", flag)
                if not match:
                    return result
                requested += int(match[1])
        if requested > (result.get("visible_gpus") or 0):
            return result
        if data.get("storage") is not None and not result.get("storage", {}).get("shared"):
            return result
        if result.get("storage", {}).get("shared") is False:
            return result
        for row in result.get("checks", []):
            if row.get("required", True) and (
                row["state"] in {"missing", "unregistered"}
                or row.get("key") in {"visible_gpus", "nvidia-smi", "libcudart.so"}
                and row["state"] != "ready"
            ):
                return result
        self._remember_slurm(environment, options)
        return result

    def storage(self, environment, op, data):
        self.require_feature(environment, "storage")
        return self.call(environment, op, data)

    def files(self, uid, op, data):
        """Look up the computing environment locally instead of taking it from a browser path."""
        entry = self.index.entry(uid)
        self.require_feature(entry["environment"], "experiment_files")
        return self.call(entry["environment"], op, {**data, "id": uid})

    def _sync_usage(self, entry, *, background=False):
        """Bound work on reconnect. A later request can continue from the committed offsets."""
        uid = entry["id"]
        with self.guard:
            lock = self.usage_locks.setdefault(uid, threading.Lock())
        # Do not hold an interactive request behind an entire background replay.
        # A short grace period lets the usual single-page sync finish first.
        if not lock.acquire(timeout=-1 if background else 0.25):
            return True
        try:
            if self.index.entry(uid)["environment"] != entry["environment"]:
                raise ValueError("Registration changed during resource synchronization")
            pages = 0
            while not self.closing.is_set():
                cursor = resources.cursor(self.index, uid)
                request = {"id": uid, "cursor": cursor}
                page = self.call(entry["environment"], "usage", request)
                if page["more"] and not any(
                    cursor.get(item["summary"]["instance"]) != item["cursor"] for item in page["items"]
                ):
                    raise ValueError("Resource sync returned a non-advancing cursor")
                resources.insert(self.index, entry, page)
                if not page["more"]:
                    if background:
                        resources.read(self.index, uid, scope=resources.ALL_TASKS, window=300)
                    return False
                pages += 1
                if not background and pages == 4:
                    return True
            return True
        finally:
            lock.release()

    def _finish_usage(self, entry):
        """Cache final measurements even when the monitoring tab was never opened."""
        try:
            self._sync_usage(entry, background=True)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, sqlite3.Error) as error:
            self.diagnostics.log("resource_summary", entry["environment"], entry["id"], error)

    def usage(self, uid, task=None, window=300, *, cache_only=False):
        """Keep cached charts readable after disconnect or on a protocol-1 legacy core."""
        entry = self.index.entry(uid)
        environment = entry["environment"]
        if environment == "demo":
            return usage.report(entry, demo.usage(entry), task, window)
        if task is not None and task not in entry["systems"]:
            raise ValueError("Unknown experiment task")
        warning = None
        syncing = False
        offline = cache_only or environment in self.offline or environment not in self.capabilities
        if entry["imported"]:
            warning = "history"
        elif not offline and "usage" not in self.capabilities[environment].get("features", []):
            warning = "upgrade"
        elif not offline:
            try:
                syncing = self._sync_usage(entry)
            except OSError:
                offline = True
            except (RuntimeError, ValueError, KeyError, TypeError) as error:
                self.diagnostics.log("resources", environment, uid, error)
                warning = "sync_error"
        scope = resources.ALL_TASKS if task is None else entry["systems"].index(task)
        page = resources.read(self.index, uid, scope=scope, window=window, syncing=syncing) or {
            "items": [],
            "jobs": [],
            "resumes": [],
            "warnings": [],
            "more": syncing,
            "timestamp": time.time(),
        }
        if warning:
            page["warnings"].append(warning)
        page["offline"] = offline
        return usage.report(entry, page, task, window)

    def restore(self, environment, *, report=False):
        """Re-register remote identities explicitly after local cache loss."""
        if environment == "demo":
            raise ValueError("Cannot import from the demo")
        response = self.call(environment, "list", {"report": True})
        entries = response if isinstance(response, list) else response["entries"]
        skipped = [] if isinstance(response, list) else response["skipped"]
        count = 0
        for entry in entries:
            try:
                self.index.register(environment, entry)
                count += 1
            except ValueError as error:
                if not report:
                    raise
                skipped.append({"id": entry["id"], "reason": str(error)})
        return {"count": count, "skipped": skipped} if report else count

    def calibration(self, environment, op, data):
        """Trial calls never write experiments or candidate rows into the client index."""
        self.require_feature(environment, "auto_optimize")
        replay = data.get("settings", {}).get("replay")
        if replay and self.index.trash(replay):
            raise ValueError("Restore the source experiment before replay")
        return self.call(environment, op, data)

    def submit(self, environment, op, data):
        uid = data["id"]
        settings = data.get("settings", {})
        if settings.get("replay") and self.index.trash(settings["replay"]):
            raise ValueError("Restore the source experiment before replay")
        if (settings.get("generation") or {}).get("tasks") or any(
            p.get("kind") == "task" and p["name"] == settings.get("profile")
            for p in self.capabilities.get(environment, {}).get("profiles", [])
        ):
            self.require_feature(environment, "composition_layout")
        if "optimization" in data.get("settings", {}):
            self.require_feature(environment, "auto_optimize")
        if data.get("settings", {}).get("check_environment"):
            self.require_feature(environment, "diagnostics")
        if "generation" in data.get("settings", {}):
            self.require_feature(environment, "generator_forms")
            form = settings["generation"]
            if (
                form.get("mode") == "property"
                or form.get("model_id")
                or any(
                    key in form.get("parameters", {})
                    for key in (
                        "lattice",
                        "sites",
                        "hall_number",
                        "use_asu",
                        "conventional",
                        "element_pairs",
                        "step_lr",
                        "anneal_type",
                        "dataset",
                        "guide_factor",
                        "record_trajectories",
                        "position_max_step_size",
                        "cell_max_step_size",
                    )
                )
            ):
                self.require_feature(environment, "generator_targets")
        if "cpu_budget" in data and environment != "demo":
            self.require_feature(environment, "cpu_budget")
        if "storage" in data:
            self.require_feature(environment, "storage")
        with self.guard:
            old = next((row for row in self.index.list() if row["id"] == uid), None)
            if old and old.get("trashed_at"):
                raise ValueError("Restore this experiment before using it")
            if old and old["environment"] != environment:
                raise ValueError("Experiment ID belongs to another environment")
            if environment == "demo":
                if op == "import":
                    raise ValueError("Choose a real environment before importing a run")
                return demo.validate(data) if op == "validate" else demo.create(self.index, data)
        result = self.call(environment, op, data)
        if op == "validate":
            return result
        self.index.register(environment, result)
        entry = self.refresh(uid)
        if op == "create" and settings.get("slurm") is not None and not old:
            tasks = (entry.get("state") or {}).get("tasks", [])
            if any(task.get("job_id") or task.get("job_ids") for task in tasks):
                self._remember_slurm(environment, settings["slurm"])
        return entry

    def _sync(self, environment, uid):
        page = self.call(environment, "records", {"id": uid, "cursor": self.index.cursor(uid)})
        self.index.insert(uid, page)
        return page["more"]

    def _drain(self, environment, uid):
        while not self.closing.is_set() and self._sync(environment, uid):
            pass

    def _busy(self, uid):
        job = self.tasks.get(uid)
        if job is not None:
            if not job.done():
                return True
            self.tasks.pop(uid)
            job.result()
        return False

    def refresh(self, uid):
        """Ask the core for state. Use bounded pages for background synchronization."""
        entry = self.index.entry(uid)
        environment = entry["environment"]
        if environment == "demo":
            with self.guard:
                return demo.update(self.index, self.index.entry(uid), "status")
        state = self.call(environment, "status", {"id": uid})
        self.index.status(uid, state)
        if (
            state["status"] in {"DONE", "FAILED", "STOPPED"}
            and (entry.get("state") or {}).get("status") != state["status"]
            and "usage" in self.capabilities.get(environment, {}).get("features", [])
            and not entry["imported"]
        ):
            self.pool.submit(self._finish_usage, entry)
        with self.guard:
            if not self._busy(uid):
                priority = not (entry.get("state") or {}).get("first_available") and any(
                    row.get("performance", {}).get("first") for row in state["tasks"]
                )
                if not priority and sum(row.get("attempted", 0) for row in state["tasks"]) > 512:
                    self.tasks[uid] = self.pool.submit(self._drain, environment, uid)
                elif self._sync(environment, uid):
                    self.tasks[uid] = self.pool.submit(self._drain, environment, uid)
        return self.index.entry(uid)

    def action(self, uid, op, request_id):
        """Keep this registration visible throughout a stop or resume, including its refresh."""
        with self.guard:
            if self.index.trash(uid):
                raise ValueError("Restore the experiment before controlling it")
            entry = self.index.entry(uid)
            if entry["imported"]:
                raise ValueError("Historical runs are read-only")
            if entry["environment"] == "demo":
                return demo.update(self.index, entry, op)
            if uid in self.controlling:
                raise RuntimeError("Wait for the current control request to finish")
            self.controlling.add(uid)
        try:
            self.call(entry["environment"], op, {"id": uid, "request_id": request_id})
            return self.refresh(uid)
        except OSError:
            # A lost acknowledgement may mean the supervisor did start.
            state = self.index.entry(uid)["state"] or {"tasks": []}
            self.index.status(uid, {**state, "status": "UNKNOWN"})
            raise
        finally:
            with self.guard:
                self.controlling.discard(uid)

    def reset(self, uid, forget):
        with self.guard:
            lock = self.usage_locks.setdefault(uid, threading.Lock())
        with lock, self.guard:
            entry = self.index.entry(uid)
            if (self.index.trash(uid) or {}).get("purge_request"):
                raise RuntimeError("Check permanent deletion status first")
            if uid in self.controlling:
                raise RuntimeError("Wait for the current control request to finish")
            if self._busy(uid):
                raise RuntimeError("Wait for the current indexing page to finish")
            if entry["environment"] == "demo" and not forget:
                raise ValueError("Demo data is local only")
            self.index.reset(uid, forget=forget)

    def move(self, environment, ids, *, restore):
        """Keep a single transaction for a batch. Never stop or resume a run implicitly."""
        with self.guard:
            if self.controlling.intersection(ids):
                raise RuntimeError("Wait for the current control request to finish")
            if any(self._busy(uid) for uid in ids):
                raise RuntimeError("Wait for the current indexing page to finish")
            self.index.move(environment, ids, restore=restore)
            for uid in ids:
                self.purge_previews.pop(uid, None)

    def purge(self, uid, op, data=None):
        """Confirm a single recycled, independently managed run and reconcile lost replies."""
        with self.guard:
            lock = self.usage_locks.setdefault(uid, threading.Lock())
        with lock:
            with self.guard:
                trash = self.index.trash(uid)
                entry = self.index.entry(uid)
                environment = entry["environment"]
                if not trash or environment == "demo" or entry["imported"] or not entry.get("experiment_dir"):
                    raise ValueError("Only a recycled managed experiment can be deleted permanently")
                self.require_feature(environment, "purge_experiment")
                payload = {"id": uid, "config_hash": entry["config_hash"]}
                pending = trash["purge_request"]
                if op == "purge":
                    if not data or data["name"] != entry["name"] or self.purge_previews.get(uid) != data["request_id"]:
                        raise ValueError("Check the experiment name and preview again")
                    if self._busy(uid) or (pending and pending != data["request_id"]):
                        raise RuntimeError("Check permanent deletion status first")
                    self.purge_previews.pop(uid, None)
                    self.index.mark_purge(uid, data["request_id"])
                    payload.update(data)
                elif op == "purge_status" and pending:
                    payload["request_id"] = pending
            reply = self.call(environment, op, payload)
            if reply["id"] != uid or reply["config_hash"] != entry["config_hash"]:
                raise ValueError("Deletion identity changed")
            with self.guard:
                if op == "purge_preview":
                    if reply["name"] != entry["name"] or reply["directory"] != entry["experiment_dir"]:
                        raise ValueError("Experiment name or directory changed")
                    if self.index.trash(uid) != trash:
                        raise ValueError("Recycle bin changed. Preview again")
                    self.purge_previews[uid] = reply["request_id"]
                elif reply["state"] == "deleted":
                    active = (self.index.trash(uid) or {}).get("purge_request")
                    if not active or active != reply["request_id"]:
                        raise ValueError("Deletion request does not match the local experiment")
                    self.index.reset(uid, forget=True)
                elif reply["state"] == "not_started" and pending:
                    self.index.mark_purge(uid, None)
            return reply

    def logs(self, uid, task, kind, offset):
        entry = self.index.entry(uid)
        if entry["environment"] == "demo":
            line = f"[DEMO] {task} · {kind} · {entry['state']['status']} · AIRSS\n"
            return {"text": line if not offset else "", "offset": len(line), "reset": not offset}
        return self.call(entry["environment"], "logs", {"id": uid, "task": task, "kind": kind, "offset": offset})

    def structure(self, cid, frame):
        row = self.index.candidate(cid)
        uid = row["experiment"]
        entry = self.index.entry(uid)
        if entry["environment"] == "demo":
            return demo.structure(row)
        return self.call(entry["environment"], "structure", {"id": uid, "pick": pick(row), "frame": frame})

    def trajectory(self, cid):
        row = self.index.candidate(cid)
        uid = row["experiment"]
        entry = self.index.entry(uid)
        if entry["environment"] == "demo" or not row["trajectory"]:
            raise ValueError("No retained trajectory for this candidate")
        return self.call(entry["environment"], "trajectory", {"id": uid, "pick": pick(row)})

    def selection(self, uid, ids, *, reference=None, stage=False):
        """Send verified identities from a single group for matching or a new relaxation stage."""
        if stage and self.index.trash(uid):
            raise ValueError("Restore the source experiment before creating a stage")
        entry = self.index.entry(uid)
        if entry["environment"] == "demo":
            raise ValueError("This operation requires real computed data")
        rows = [self.index.candidate(cid) for cid in ids]
        if any(row["experiment"] != uid for row in rows) or len({(r["task"], r["composition"]) for r in rows}) != 1:
            raise ValueError("Choose candidates within one experiment, task and composition")
        if stage and entry.get("mode") == "generate":
            self.require_feature(entry["environment"], "replay_selection")
            if entry["incomplete"] or any(row["status"] != "GENERATED" for row in rows):
                raise ValueError("Select generated candidates after indexing is complete")
        elif entry["incomplete"] or any(row["status"] != "CONVERGED" for row in rows):
            raise ValueError("Select converged candidates after indexing is complete")
        data = {"id": uid, "items": [pick(row) for row in rows]}
        if stage:
            return self.call(entry["environment"], "stage", data)
        return self.call(entry["environment"], "compare", {**data, "reference": reference})
