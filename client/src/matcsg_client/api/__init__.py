"""Same-origin loopback API and the offline workbench assets."""

import csv
import secrets
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from matcsg_client import PROTOCOL, __version__
from matcsg_client.api.download import download
from matcsg_client.api.models import (
    Calibration,
    Compare,
    ConnectionAttempt,
    CsvInput,
    Defaults,
    Diagnostics,
    DirectoryPage,
    Discovery,
    Experiment,
    ExperimentBatch,
    ExperimentFile,
    ExperimentFiles,
    ExperimentView,
    Export,
    Formulas,
    GeneratorProject,
    Host,
    Identifier,
    ImportRun,
    InstallPlan,
    NewFolder,
    NodeCheck,
    Operation,
    PreferencesRequest,
    PurgeConfirmation,
    Registration,
    RegistrationPreview,
    Selection,
    Stage,
    StorageAuthorization,
    StorageCheck,
    Submission,
    Template,
)
from matcsg_client.connections import aliases
from matcsg_client.connections.desktop import Login, SshError
from matcsg_client.export import archive
from matcsg_client.installation import installation_plan
from matcsg_client.usage import csv_report
from matcsg_client.workbench import Workbench, read_formulas


def _error(request, error):
    request.app.state.workbench.diagnostics.log("api", error=error)
    if isinstance(error, RequestValidationError):
        return JSONResponse({"detail": "Invalid request fields"}, status_code=422)
    if isinstance(error, sqlite3.Error):
        return JSONResponse({"detail": "Local index unavailable. Check disk space and permissions."}, status_code=503)
    if isinstance(error, SshError):
        return JSONResponse({"detail": str(error), "ssh_error": error.reason}, status_code=502)
    if isinstance(error, ConnectionError):
        return JSONResponse({"detail": str(error)}, status_code=502)
    code = 404 if isinstance(error, KeyError) else 503 if isinstance(error, OSError) else 400
    return JSONResponse({"detail": str(error)}, status_code=code)


def create_app(root: Path, token: str, port: int, static: Path | None = None) -> FastAPI:
    """Build a single-user API. The launcher delivers a random session secret via a URL fragment."""
    work = Workbench(root)
    prefs = work.preferences
    origin = f"http://127.0.0.1:{port}"

    @asynccontextmanager
    async def lifetime(_):
        try:
            yield
        finally:
            work.close()

    app = FastAPI(lifespan=lifetime, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.workbench = work
    api = APIRouter(prefix="/api/v1")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        h = request.headers
        if h.get("host") != f"127.0.0.1:{port}" or h.get("origin", origin) != origin:
            return JSONResponse({"detail": "Untrusted host or origin"}, status_code=403)
        if request.url.path.startswith("/api/"):
            supplied = h.get("x-matcsg-session", "")
            if not token or not secrets.compare_digest(supplied.encode(), token.encode()):
                return JSONResponse({"detail": "Reopen MATCSG from its launcher"}, status_code=401)
            if request.method != "GET" and (h.get("origin") != origin or h.get("x-matcsg-csrf") != "1"):
                return JSONResponse({"detail": "Missing same-origin request proof"}, status_code=403)
            length = h.get("content-length", "0")
            if (
                len(length) > 10
                or not length.isascii()
                or not length.isdigit()
                or int(length) > 4 * 1024 * 1024
                or "transfer-encoding" in h
            ):
                return JSONResponse({"detail": "Maximum request size is 4 MiB"}, status_code=413)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; worker-src 'self' blob:; font-src 'self' data:; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return response

    for error in (OSError, KeyError, ValueError, RuntimeError, csv.Error, sqlite3.Error, RequestValidationError):
        app.add_exception_handler(error, _error)

    @api.get("/environments")
    def environments():
        return {
            "environments": [host for host in prefs.environments.values() if not host.get("temporary")],
            "settings": prefs.settings,
            "first_launch": prefs.first_launch and not work.index.list(),
            "offline": work.offline,
            **({"desktop_ssh": True} if work.desktop_ssh else {}),
            "templates": prefs.templates,
            "version": __version__,
            "protocol": PROTOCOL,
        }

    @api.post("/environments")
    def add_environment(data: Host):
        return prefs.add_host(data.name, data.host, data.port, temporary=data.temporary)

    @api.get("/ssh/aliases")
    def ssh_aliases():
        return aliases()

    @api.post("/installation/plan")
    def install_plan(data: InstallPlan):
        return installation_plan(data)

    @api.post("/environments/{eid}/diagnostics")
    def environment_diagnostics(eid: str, data: Diagnostics):
        work.require_feature(eid, "diagnostics")
        return work.call(eid, "diagnostics", data.model_dump(exclude_none=True))

    @api.get("/environments/{eid}/generators")
    def generators(eid: str):
        work.require_feature(eid, "generator_forms")
        return work.call(eid, "generators", {})

    @api.get("/environments/{eid}/pyxtal-symmetry")
    def pyxtal_symmetry(
        eid: str, space_group: int = Query(ge=1, le=230), hall_number: int | None = Query(None, ge=1, le=530)
    ):
        work.require_feature(eid, "generator_targets")
        return work.call(eid, "pyxtal_symmetry", {"space_group": space_group, "hall_number": hall_number})

    @api.get("/environments/{eid}/registrations")
    def registrations(eid: str):
        work.require_feature(eid, "registrations")
        return work.call(eid, "registrations", {})

    @api.post("/environments/{eid}/registrations/discover")
    def discover_project(eid: str, data: GeneratorProject):
        work.require_feature(eid, "generator_project_discovery")
        return work.call(eid, "registration_discover", data.model_dump(exclude_none=True))

    @api.post("/environments/{eid}/registrations/preview")
    def registration_preview(eid: str, data: RegistrationPreview):
        work.require_feature(eid, "registrations")
        if data.entry.mode == "shared":
            work.require_feature(eid, "shared_generator_profiles")
        if data.entry.model_dirs is not None:
            work.require_feature(eid, "generator_project_discovery")
        return work.call(eid, "registration_preview", data.model_dump(exclude_none=True))

    @api.post("/environments/{eid}/registrations")
    def register(eid: str, data: Registration):
        work.require_feature(eid, "registrations")
        if data.entry.mode == "shared":
            work.require_feature(eid, "shared_generator_profiles")
        if not data.confirmed:
            raise ValueError("Confirm the registration preview")
        if data.entry.model_dirs is not None:
            work.require_feature(eid, "generator_project_discovery")
        return work.call(eid, "registration_save", data.model_dump(exclude_none=True))

    def login(eid: str, data: Discovery, *, silent=False):
        host = prefs.environments[eid]
        if not work.desktop_ssh or host["kind"] != "ssh":
            if data.attempt or silent or data.language or data.theme:
                raise ValueError("Desktop SSH is unavailable")
            return None
        if silent and host.get("temporary"):
            raise ValueError("Automatic connection requires a saved host")
        return Login(
            data.attempt or uuid4().hex,
            silent,
            data.language or prefs.settings["language"],
            data.theme or prefs.settings.get("theme", "light"),
        )

    @api.post("/environments/{eid}/discover")
    def discover(eid: str, data: Discovery | None = None):
        return work.discover(eid, login=login(eid, data or Discovery()))

    def desktop_session(eid: str):
        if not work.desktop_ssh or prefs.environments[eid]["kind"] != "ssh":
            raise ValueError("Desktop SSH is unavailable")
        # Never queue cancellation behind a background index read on this session.
        return work.sessions.get(eid) or work.session(eid)

    @api.get("/environments/{eid}/connection")
    def connection(eid: str):
        return desktop_session(eid).status()

    @api.post("/environments/{eid}/connection/cancel")
    def cancel_login(eid: str, data: ConnectionAttempt):
        desktop_session(eid).interrupt(data.attempt)

    @api.get("/environments/{eid}/resources")
    def node_resources(eid: str):
        return work.node(eid)

    @api.get("/environments/{eid}/slurm-resources")
    def slurm_resources(eid: str, refresh: bool = False):
        return work.slurm_resources(eid, refresh=refresh)

    @api.post("/environments/{eid}/defaults")
    def defaults(eid: str, data: Defaults):
        with work.guard:
            if work.capabilities.get(eid, {}).get("slurm_only") and data.execution != "slurm":
                raise ValueError("This host requires Slurm")
            return prefs.configure(
                eid, defaults=data.model_dump(exclude={"saved_mode"}, exclude_none=True), saved_mode=data.saved_mode
            )

    @api.post("/environments/{eid}/check")
    def check(eid: str, data: Selection | None = None):
        selection = data or Selection()
        if selection.silent and (selection.direct_agent or selection.directory is not None):
            raise ValueError("Automatic connection cannot change the remote environment")
        return work.check(
            eid,
            restart=True,
            directory=selection.directory,
            direct_agent=selection.direct_agent,
            login=login(eid, selection, silent=selection.silent),
        )

    @api.post("/environments/{eid}/restore")
    def restore(eid: str):
        return work.restore(eid, report=True)

    @api.post("/environments/{eid}/probe")
    def probe(eid: str, data: NodeCheck):
        if not data.confirmed or eid == "demo":
            raise ValueError("Confirm a real compute-node allocation")
        if data.target is not None:
            work.require_feature(eid, "diagnostics")
        if data.storage is not None:
            work.require_feature(eid, "storage")
        return work.probe(eid, data.model_dump(exclude={"confirmed"}, exclude_none=True))

    @api.get("/environments/{eid}/storage")
    def storage_roots(eid: str):
        return work.storage(eid, "storage_roots", {})

    @api.post("/environments/{eid}/storage/check")
    def storage_check(eid: str, data: StorageCheck):
        return work.storage(eid, "storage_check", data.model_dump(exclude_none=True))

    @api.post("/environments/{eid}/storage/authorize")
    def authorize(eid: str, data: StorageAuthorization):
        if not data.confirmed:
            raise ValueError("Storage authorization requires confirmation")
        return work.storage(eid, "storage_authorize", data.model_dump())

    @api.post("/environments/{eid}/storage/browse")
    def browse(eid: str, data: DirectoryPage):
        return work.storage(eid, "storage_browse", data.model_dump())

    @api.post("/environments/{eid}/storage/mkdir")
    def mkdir(eid: str, data: NewFolder):
        return work.storage(eid, "storage_mkdir", data.model_dump())

    @api.delete("/environments/{eid}")
    def remove_environment(eid: str, temporary: bool = False):
        if any(row["environment"] == eid for row in work.index.list()):
            raise ValueError("Remove local experiment registrations before removing this connection")
        with work.guard:
            if temporary and not prefs.environments.get(eid, {}).get("temporary"):
                return
            if session := work.sessions.pop(eid, None):
                session.close()
            work.capabilities.pop(eid, None)
            work.offline.pop(eid, None)
            prefs.remove_host(eid)

    @api.get("/capabilities")
    def capabilities(environment: str):
        return work.check(environment)

    @api.post("/preferences")
    def update_preferences(data: PreferencesRequest):
        prefs.update(**data.model_dump(exclude_none=True))

    @api.get("/environments/{eid}/draft")
    def draft(eid: str):
        return prefs.experiment_draft(eid)

    @api.post("/environments/{eid}/draft")
    def save_draft(eid: str, data: dict):
        if set(data) - {
            "settings",
            "step",
            "flowVersion",
            "seedDraft",
            "storage",
            "formulas",
            "uid",
            "target",
            "params",
            "seed",
            "scheduler",
            "tasks",
            "taskInput",
            "cpuBudget",
        }:
            raise ValueError("Invalid draft fields")
        return prefs.experiment_draft(eid, data)

    @api.post("/templates")
    def update_template(data: Template):
        prefs.template(data.name, data.model_dump(exclude_none=True).get("value"))
        return prefs.templates

    @api.post("/formulas")
    def parse_csv(data: CsvInput):
        return read_formulas(data.text)

    @api.post("/formulas/validate")
    def formulas(data: Formulas):
        if data.environment == "demo":
            from matcsg_client.demo import formula_report

            return formula_report(data.formulas)
        return work.call(data.environment, "formulas", {"formulas": data.formulas})

    @api.post("/calibrations")
    def start_calibration(data: Calibration):
        return work.calibration(
            data.environment, "calibration_start", data.model_dump(exclude={"environment"}, exclude_none=True)
        )

    @api.get("/calibrations/{uid}/status")
    def calibration_status(uid: Identifier, environment: str):
        return work.calibration(environment, "calibration_status", {"id": uid})

    @api.get("/calibrations/{uid}/results")
    def calibration_results(uid: Identifier, environment: str, offset: int = Query(0, ge=0)):
        return work.calibration(environment, "calibration_results", {"id": uid, "offset": offset})

    @api.post("/calibrations/{uid}/cancel")
    def cancel_calibration(uid: Identifier, environment: str):
        return work.calibration(environment, "calibration_cancel", {"id": uid})

    @api.post("/experiments/validate")
    def validate(data: Experiment):
        return work.submit(data.environment, "validate", data.model_dump(exclude={"environment"}, exclude_none=True))

    @api.post("/experiments")
    def create(data: Submission):
        return work.submit(data.environment, "create", data.model_dump(exclude={"environment"}, exclude_none=True))

    @api.post("/experiments/import")
    def import_run(data: ImportRun):
        return work.submit(data.environment, "import", data.model_dump(exclude={"environment"}))

    @api.get("/experiments")
    def experiments(trashed: bool = False):
        return work.index.list(trashed=trashed)

    @api.post("/experiments/trash")
    def trash(data: ExperimentBatch):
        work.move(data.environment, data.ids, restore=False)

    @api.post("/experiments/restore")
    def restore_local(data: ExperimentBatch):
        work.move(data.environment, data.ids, restore=True)

    @api.get("/experiments/{uid}/view")
    def experiment_view(uid: Identifier):
        return work.index.view(uid)

    @api.post("/experiments/{uid}/view")
    def save_view(uid: Identifier, data: ExperimentView):
        work.index.save_view(uid, data.model_dump())

    @api.post("/experiments/{uid}/purge/preview")
    def purge_preview(uid: Identifier):
        return work.purge(uid, "purge_preview")

    @api.post("/experiments/{uid}/purge")
    def purge(uid: Identifier, data: PurgeConfirmation):
        return work.purge(uid, "purge", data.model_dump())

    @api.post("/experiments/{uid}/purge/status")
    def purge_status(uid: Identifier):
        return work.purge(uid, "purge_status")

    @api.get("/experiments/{uid}/status")
    def status(uid: str):
        return work.refresh(uid)

    @api.get("/experiments/{uid}/first-ready")
    def first_ready(uid: str):
        entry = work.index.entry(uid)
        if entry["imported"] or not (entry.get("resources") or {}).get("automatic"):
            return {"ready": False}
        return work.call(entry["environment"], "first_ready", {"id": uid})

    @api.get("/experiments/{uid}/files")
    def locations(uid: str):
        return work.files(uid, "files", {})

    @api.post("/experiments/{uid}/files")
    def files(uid: str, data: ExperimentFiles):
        return work.files(uid, "files", data.model_dump())

    @api.post("/experiments/{uid}/files/preview")
    def preview(uid: str, data: ExperimentFile):
        return work.files(uid, "file_preview", data.model_dump())

    @api.post("/experiments/{uid}/files/structure")
    def file_structure(uid: str, data: ExperimentFile):
        return work.files(uid, "file_structure", data.model_dump())

    @api.post("/experiments/{uid}/files/download")
    def file_download(uid: str, data: ExperimentFile):
        return download(work, uid, data.model_dump())

    @api.get("/experiments/{uid}/resources")
    def monitoring(
        uid: str,
        task: str | None = None,
        window: str = Query("300", pattern="^(0|300|1800|3600)$"),
        cache_only: bool = False,
    ):
        return work.usage(uid, task, int(window), cache_only=cache_only)

    @api.get("/experiments/{uid}/resources/summary")
    def resource_summary(uid: str, format: Literal["json", "csv"] = "json", cache_only: bool = False):
        result = work.usage(uid, cache_only=cache_only)
        result.pop("series")
        if format == "csv":
            return Response(
                csv_report(result),
                media_type="text/csv",
                headers={"Content-Disposition": f'attachment; filename="resources-{uid}.csv"'},
            )
        return result

    @api.post("/experiments/{uid}/stop")
    def stop(uid: str, data: Operation):
        if not data.confirmed:
            raise ValueError("Confirmation required")
        return work.action(uid, "stop", data.request_id)

    @api.post("/experiments/{uid}/resume")
    def resume(uid: str, data: Operation):
        if not data.confirmed:
            raise ValueError("Confirmation required")
        return work.action(uid, "resume", data.request_id)

    @api.delete("/experiments/{uid}")
    def forget(uid: str, forget: bool = False):
        work.reset(uid, forget)

    @api.get("/experiments/{uid}/summary")
    def summary(uid: str):
        entry = work.index.entry(uid)
        return {"groups": work.index.summary(uid), "incomplete": entry["incomplete"], "state": entry["state"]}

    @api.get("/experiments/{uid}/results")
    def results(
        uid: str,
        task: str,
        composition: str,
        top_n: int = Query(10, ge=0, le=100000),
        window: float | None = Query(None, ge=0, allow_inf_nan=False),
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=500),
        view: str = "ranked",
        anchor: Identifier | None = None,
    ):
        work.index.entry(uid)
        return work.index.results(
            uid, task, composition, top_n=top_n, window=window, offset=offset, limit=limit, view=view, anchor=anchor
        )

    @api.get("/experiments/{uid}/logs")
    def logs(uid: str, task: str, kind: str, offset: int | None = Query(None, ge=0)):
        return work.logs(uid, task, kind, offset)

    @api.get("/candidates/{cid}")
    def candidate(cid: str):
        return work.index.candidate(cid)

    @api.get("/candidates/{cid}/structure")
    def structure(cid: str, frame: int | None = Query(None, ge=0)):
        return work.structure(cid, frame)

    @api.get("/candidates/{cid}/trajectory")
    def trajectory(cid: str):
        return work.trajectory(cid)

    @api.post("/experiments/{uid}/compare")
    def compare(uid: str, data: Compare):
        return work.selection(uid, data.ids, reference=data.reference)

    @api.post("/experiments/{uid}/stage")
    def stage(uid: str, data: Stage):
        return work.selection(uid, data.ids, stage=True)

    @api.post("/experiments/{uid}/export")
    def export(uid: str, data: Export):
        bundle = archive(work, uid, data)
        return StreamingResponse(
            iter(lambda: bundle.read(65536), b""),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="matcsg-results.zip"'},
            background=BackgroundTask(bundle.close),
        )

    @api.get("/diagnostics")
    def diagnostics(level: str = "", experiment: str = "", since: str = ""):
        return work.diagnostics.preview(level, experiment, since)

    app.include_router(api)
    if static is not None:
        app.mount("/", StaticFiles(directory=static, html=True))
    return app
