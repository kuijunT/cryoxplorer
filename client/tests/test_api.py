"""Exercise the private HTTP boundary without importing the Linux scientific package."""

import base64
import csv
import io
import json
import secrets
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from matcsg_client import __version__
from matcsg_client.api import create_app

BASE = "http://127.0.0.1:8191"
V1 = "/api/v1"


@pytest.fixture
def web(tmp_path):
    token = secrets.token_urlsafe()
    app = create_app(tmp_path, token, 8191)
    headers = {"x-matcsg-session": token, "origin": BASE, "x-matcsg-csrf": "1"}
    with TestClient(app, base_url=BASE, headers=headers) as client:
        yield client


def _demo(name="Si · trial", count=3, backend: str | None = "symmetrix") -> dict:
    return {
        "environment": "demo",
        "id": uuid4().hex,
        "settings": {
            "name": name,
            "formulas": ["Si", "NaCl", "Si"],
            "options": {"num_structures": count},
            "relaxation": {"backend": backend} if backend else {},
        },
    }


def _submit(web, data):
    preflight = web.post(V1 + "/experiments/validate", json=data)
    assert preflight.status_code == 200, preflight.text
    data["preview"] = preflight.json()["preview"]
    result = web.post(V1 + "/experiments", json=data)
    assert result.status_code == 200, result.text
    return V1 + "/experiments/" + data["id"]


def test_local_parameter_pins_survive_a_legacy_preferences_save(web, tmp_path):
    from matcsg_client.settings import Preferences

    pins = {"airss.formula": ["NFORM", "SYMMETRY", "raw-seed"], "crystalflow.formula": []}
    original = {"language": "zh", "environment": "demo"}
    assert web.post(V1 + "/preferences", json={**original, "pinned": pins}).is_success
    assert web.post(V1 + "/preferences", json={**original, "theme": "dark"}).is_success
    assert Preferences(tmp_path).settings["pinned"] == pins
    assert web.get(V1 + "/environments").json()["settings"]["pinned"] == pins
    assert web.post(V1 + "/preferences", json={**original, "pinned": {"pyxtal": ["../path"]}}).status_code == 422
    _submit(web, _demo())
    assert "pinned" not in web.get(V1 + "/experiments").json()[0]["settings"]


def test_storage_requires_real_capability_and_confirmation(web, monkeypatch):
    work = web.app.state.workbench
    calls = []

    def call(environment, op, data):
        calls.append((environment, op, data))
        return []

    monkeypatch.setattr(work, "call", call)
    path = V1 + "/environments/site/storage"
    assert web.get(path).status_code == 400
    data = dict(_demo(), storage="/data")
    assert web.post(V1 + "/experiments/validate", json=data).status_code == 400
    data["environment"] = "site"
    assert web.post(V1 + "/experiments/validate", json=data).status_code == 400
    work.capabilities["site"] = {"features": ["storage"]}
    args = {"path": "/data", "confirmed": False}
    assert web.post(path + "/authorize", json=args).status_code == 400
    assert not calls
    args["confirmed"] = True
    assert web.post(path + "/authorize", json=args).status_code == 200
    assert calls[-1] == ("site", "storage_authorize", args)
    for method, args in [
        ("check", {"path": ""}),
        ("browse", {"path": "/data"}),
        ("mkdir", {"path": "/data", "name": "A"}),
    ]:
        assert web.post(path + "/" + method, json=args).status_code == 200
        assert calls[-1][1] == "storage_" + method
    assert web.post(V1 + "/experiments/validate", json=data).status_code == 200
    assert calls[-1][2]["storage"] == "/data"
    assert "storage" not in calls[-1][2]["settings"]
    assert (
        web.post(V1 + "/environments/site/probe", json={"confirmed": True, "slurm": {}, "storage": "/data"}).status_code
        == 200
    )
    assert calls[-1] == ("site", "probe", {"storage": "/data", "slurm": {}})


def test_first_result_hint_is_scoped_and_does_not_sync_unverified_rows(web, monkeypatch):
    work = web.app.state.workbench
    calls = []

    def respond(environment, op, data):
        calls.append((environment, op, data))
        return {"ready": True}

    monkeypatch.setattr(work, "call", respond)
    for automatic, imported in ((False, False), (True, True), (True, False)):
        uid = uuid4().hex
        work.index.register("site", {"id": uid, "imported": imported, "resources": {"automatic": automatic}})
        assert web.get(f"{V1}/experiments/{uid}/first-ready").json() == {"ready": automatic and not imported}
        assert work.index.entry(uid)["state"] is None
    assert calls == [("site", "first_ready", {"id": uid})]


def test_file_download_pins_identity_and_streams_chunks(web, monkeypatch):
    work = web.app.state.workbench
    uid = uuid4().hex
    work.index.register("site", {"id": uid})
    url = V1 + "/experiments/" + uid + "/files"
    args = {"section": "outputs", "path": "Si/generation/硅.cell"}
    assert web.post(url, json=args).status_code == 400
    work.capabilities["site"] = {"features": ["experiment_files"]}
    offsets = []
    content = b"a" * (1024 * 1024) + b"xyz"

    def call(environment, op, data):
        assert environment == "site" and data["id"] == uid
        if op == "file_read":
            start = data.get("offset", 0)
            if start:
                assert data["version"] == "immutable"
            offsets.append(start)
            chunk = content[start : start + 1024 * 1024]
            return {"size": len(content), "version": "immutable", "data": base64.b64encode(chunk).decode()}
        return {"op": op}

    monkeypatch.setattr(work, "call", call)
    assert web.get(url).json()["op"] == "files"
    assert web.post(url, json=args).json()["op"] == "files"
    assert web.post(url, json={**args, "section": "private"}).status_code == 422
    assert web.post(url, json={**args, "id": uuid4().hex}).status_code == 422
    for action in ("preview", "structure"):
        assert web.post(url + "/" + action, json=args).json()["op"] == "file_" + action
    reply = web.post(url + "/download", json=args)
    assert offsets == [0, 1024 * 1024]
    assert reply.content == content and reply.headers["content-length"] == str(len(content))
    assert reply.headers["content-disposition"].endswith("%E7%A1%85.cell")


@pytest.mark.parametrize(
    "headers,code",
    [
        ({"host": "evil.example:8191"}, 403),
        ({"origin": "http://localhost:8191"}, 403),
        ({"x-matcsg-session": "wrong"}, 401),
        ({"x-matcsg-csrf": "0"}, 403),
        ({"content-length": "4300000"}, 413),
        ({"transfer-encoding": "chunked"}, 413),
    ],
)
def test_request_guard(web, headers, code):
    assert (
        web.post(V1 + "/preferences", headers=headers, json={"language": "en", "environment": "demo"}).status_code
        == code
    )
    assert web.get(V1 + "/environments").json()["settings"]["language"] == "zh"


def test_no_implicit_sessions_or_cross_origin_writes(web):
    del web.headers["origin"]
    assert web.post(V1 + "/templates", json={"name": "t", "value": {}}).status_code == 403
    result = web.get(V1 + "/experiments")
    assert result.status_code == 200 and result.json() == []
    assert "frame-ancestors 'none'" in result.headers["content-security-policy"]
    assert "unsafe-eval" not in result.headers["content-security-policy"]
    assert result.headers["cache-control"] == "no-store"
    del web.headers["x-matcsg-session"]
    assert web.get(V1 + "/experiments").status_code == 401


def test_formula_csv_validation_and_seed_preview(web):
    csv_rows = web.post(V1 + "/formulas", json={"text": '\ufeffformula,ref\n"Si","A,B"\nNaCl,C\n'})
    assert csv_rows.json() == ["Si", "NaCl"]
    for text in ("formula,formula\nSi,Ge", "id\n1", "formula,x\n,2", "formula\nSi,Ge", 'formula\n"Si'):
        assert web.post(V1 + "/formulas", json={"text": text}).status_code == 400
    systems = {"environment": "demo", "formulas": ["Si", "INVALID!", "Fe2O3", "C999"]}
    assert web.post(V1 + "/formulas/validate", json=systems).json() == ["Si", None, "Fe2O3", None]
    data = _demo()
    data["settings"]["seed"] = "#FORMULA=C\n#CUSTOM=raw\n"
    checked = web.post(V1 + "/experiments/validate", json=data).json()
    assert checked["attempts"] == 6 and checked["seed"] == "#FORMULA=Si\n#CUSTOM=raw\n"
    assert not web.get(V1 + "/experiments").json()
    assert web.post(V1 + "/experiments", json={**data, "preview": "stale"}).status_code == 400


def test_local_demo_lifecycle_and_archive(web):
    data = _demo(count=16)
    url = _submit(web, data)
    assert web.post(V1 + "/experiments", json=data).status_code == 200
    assert len(web.get(V1 + "/experiments").json()) == 1
    assert web.post(url + "/stop", json={"request_id": uuid4().hex, "confirmed": False}).status_code == 400
    action = {"request_id": uuid4().hex, "confirmed": True}
    assert web.post(url + "/stop", json=action).json()["state"]["status"] == "STOPPED"
    assert web.post(url + "/resume", json={**action, "request_id": uuid4().hex}).json()["state"]["status"] == "RUNNING"
    status: dict = {}
    for _ in range(8):
        status = web.get(url + "/status").json()
    assert status["state"]["status"] == "DONE" and not status["incomplete"]
    groups = web.get(url + "/summary").json()["groups"]
    assert len(groups) == 2 and all(row["attempted"] == 16 for row in groups)
    query = "?task=Si&composition=Si"
    result = web.get(url + "/results" + query + "&top_n=2").json()
    assert result["count"] == 2 and result["rows"][0]["delta"] == 0
    assert web.get(url + "/results" + query + "&limit=501").status_code == 422
    assert web.get(url + "/results" + query + "&window=-1").status_code == 422
    cid = result["rows"][0]["id"]
    assert web.get(V1 + "/candidates/" + cid + "/trajectory").status_code == 400
    assert web.get(V1 + "/candidates/" + cid).json()["experiment"] == data["id"]
    geom = web.get(V1 + "/candidates/" + cid + "/structure").json()
    assert geom["relaxed"]["volume"] > 0 and len(geom["initial"]["positions"]) == 8
    assert web.post(url + "/compare", json={"ids": [cid]}).status_code == 400
    assert web.post(url + "/stage", json={"ids": [cid]}).status_code == 400
    assert web.post(url + "/export", json={"formats": ["cif"]}).status_code == 400
    response = web.post(url + "/export", json={"formats": ["csv"], "top_n": 2})
    assert response.status_code == 200
    with ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("provenance.json"))["count"] == 4
        rows = list(csv.DictReader(io.StringIO(archive.read("DEMO.csv").decode("utf-8-sig"))))
        assert len(rows) == 4 and all(row["source"] == "DEMO" and row["status"] == "CONVERGED" for row in rows)
        assert [row["task"] for row in rows] == ["NaCl", "NaCl", "Si", "Si"]
    assert "DEMO" in web.get(url + "/logs?task=Si&kind=events").json()["text"]
    other = _submit(web, _demo(name="Other"))
    assert web.post(other + "/export", json={"formats": ["csv"], "ids": [cid]}).status_code == 400
    assert web.delete(url + "?forget=true").status_code == 200
    assert web.get(V1 + "/candidates/" + cid).status_code == 404


def test_generation_only_and_demo_cannot_import(web):
    data = _demo(count=1, backend=None)
    data["settings"]["formulas"] = ["Fe2O3"]
    url = _submit(web, data)
    assert web.get(url + "/status").json()["state"]["status"] == "DONE"
    query = url + "/results?task=Fe2O3&composition=Fe2O3"
    assert web.get(query).json()["count"] == 0
    row = web.get(query + "&view=GENERATED").json()["rows"][0]
    geometry = web.get(V1 + "/candidates/" + row["id"] + "/structure").json()
    assert geometry["initial"]["elements"] == ["Fe", "Fe", "O", "O", "O"] and "relaxed" not in geometry
    registration = {"id": uuid4().hex, "environment": "demo", "name": "read", "path": "/etc"}
    assert web.post(V1 + "/experiments/import", json=registration).status_code == 400


def test_theme_is_optional_and_preserved_by_legacy_updates(web, tmp_path):
    """Reject arbitrary styles and keep the selected theme when another preference changes."""
    base = {"environment": "demo", "language": "zh"}
    assert web.post(V1 + "/preferences", json=base).status_code == 200
    assert web.get(V1 + "/environments").json()["settings"] == base
    assert web.post(V1 + "/preferences", json={**base, "theme": "dark"}).status_code == 200
    assert web.post(V1 + "/preferences", json={**base, "theme": "unknown"}).status_code == 422
    assert web.post(V1 + "/preferences", json={**base, "language": "en"}).status_code == 200
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved == {"language": "en", "theme": "dark", "environment": "demo"}
    assert web.get(V1 + "/environments").json()["settings"] == saved


def test_wizard_saves_only_finished_connections(web, tmp_path):
    data = {"host": "user@cluster", "name": "HPC", "temporary": True}
    uid = web.post(V1 + "/environments", json=data).json()["id"]
    url = V1 + f"/environments/{uid}"
    assert not (tmp_path / "environments.json").exists()
    response = web.get(V1 + "/environments").json()
    assert response["first_launch"] and uid not in {e["id"] for e in response["environments"]}
    assert web.post(V1 + "/preferences", json={"language": "en", "environment": uid}).status_code == 400
    web.post(V1 + "/environments", json={"host": "second", "name": "Other"})
    assert uid not in json.loads((tmp_path / "environments.json").read_text())
    assert web.post(url + "/defaults", json={"execution": "direct", "slurm": {}}).status_code == 200
    assert web.delete(url + "?temporary=true").status_code == 200
    saved = json.loads((tmp_path / "environments.json").read_text())[uid]
    assert "temporary" not in saved and saved["host"] == "user@cluster"


def test_connection_and_preference_persistence_without_credentials(web, tmp_path):
    profile = {"host": "user@cluster", "name": "HPC"}
    assert web.post(V1 + "/environments", json={**profile, "password": "do-not-store"}).status_code == 422
    assert web.post(V1 + "/environments", json={**profile, "host": "-oProxyCommand=id"}).status_code == 400
    env = web.post(V1 + "/environments", json=profile).json()
    assert env["kind"] == "ssh"
    assert web.post(V1 + "/preferences", json={"language": "en", "environment": env["id"]}).status_code == 200
    assert json.loads((tmp_path / "settings.json").read_text())["language"] == "en"
    template = {"name": "Si 01", "value": _demo()["settings"]}
    for invalid in ({"password": "private"}, {"relaxation": {"token": "private"}}, {"slurm": {"shell": "private"}}):
        assert (
            web.post(V1 + "/templates", json={"name": "Unsafe", "value": {**template["value"], **invalid}}).status_code
            == 422
        )
    assert not (tmp_path / "templates.json").exists()
    assert web.post(V1 + "/templates", json=template).json()["Si 01"] == template["value"]
    assert web.post(V1 + "/templates", json={"name": "Si 01", "value": None}).json() == {}
    assert web.delete(V1 + "/environments/" + env["id"]).status_code == 200
    assert web.get(V1 + "/environments").json()["settings"]["environment"] == "demo"
    events = web.get(V1 + "/diagnostics?level=ERROR")
    assert events.json()["events"] and "do-not-store" not in events.text
    assert web.headers["x-matcsg-session"] not in events.text
    for file in (tmp_path / "logs").glob("*"):
        assert "do-not-store" not in file.read_text()


def test_demo_initializes_only_on_explicit_demo_check(web):
    assert web.get(V1 + "/experiments").json() == []
    for _ in range(2):
        assert web.post(V1 + "/environments/demo/check", json={}).json()["core"] == "DEMO"
        assert len(web.get(V1 + "/experiments").json()) == 5


def test_fresh_launch_resources_and_csv_routes(web):
    assert web.get(V1 + "/environments").json()["first_launch"]
    assert web.get(V1 + "/experiments").json() == []
    assert web.post(V1 + "/environments/demo/check", json={}).status_code == 200
    node = web.get(V1 + "/environments/demo/resources").json()
    assert node["demo"] and node["gpus"] and node["cores"] == 32
    entry = web.get(V1 + "/experiments").json()[0]
    url = V1 + f"/experiments/{entry['id']}/resources"
    data = web.get(url + "?window=300").json()
    assert data["demo"] and data["total"]["current"]["cpu"] > 0
    assert 1 < len(data["series"]) <= 600
    assert web.get(url + "?window=-1").status_code == 422
    assert web.get(url + "?task=invalid").status_code == 400
    selected = web.get(url, params={"task": entry["systems"][0], "window": 0}).json()
    assert selected["task"] == entry["systems"][0]
    assert selected["series"][-1]["rss"] < data["series"][-1]["rss"]
    summary = web.get(url + "/summary").json()
    assert "series" not in summary and summary["total"]["cpu_hours"] > 0
    response = web.get(url + "/summary?format=csv")
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0]["simulated"] == "True" and rows[0]["scope"] == "ALL"
    assert len(rows) == len(entry["systems"]) + 1
    assert web.get(url + "/summary?format=script").status_code == 422
    assert web.post(V1 + "/environments/demo/discover", json={}).status_code == 400


def test_environment_wizard_rejects_secret_fields_and_keeps_verified_entry(web, tmp_path, monkeypatch):
    profile = {"name": "CPU", "host": "user@host", "port": 2211}
    for port in (-1, 0, 65536, "22", True):
        assert web.post(V1 + "/environments", json={**profile, "port": port}).status_code == 422
    stored = web.post(V1 + "/environments", json=profile).json()
    uid = stored["id"]
    url = V1 + f"/environments/{uid}"
    work = web.app.state.workbench
    calls = []

    def request(eid, op, data):
        calls.append((eid, op, data))
        if op == "discover":
            return {"node": {"host": "login"}, "environments": ["~/.Structure-search"]}
        if op == "check":
            return {"slurm_only": True, "features": ["node_resources"]}
        if op == "node":
            return {"host": "login"}
        pytest.fail(op)

    monkeypatch.setattr(work, "call", request)
    assert web.post(url + "/discover", json={}).json()["node"]["host"] == "login"
    assert web.post(url + "/check", json={"directory": "~/.Structure-search", "key": "bad"}).status_code == 422
    assert web.post(url + "/check", json={"directory": "~/.Structure-search"}).status_code == 200
    assert calls[-1][2] == {"directory": "~/.Structure-search"}
    assert web.get(url + "/resources").json()["host"] == "login"
    assert web.post(url + "/defaults", json={"execution": "direct", "slurm": {}}).status_code == 400
    data = {"execution": "slurm", "slurm": {"cpus_per_task": 4, "memory": "4G", "partition": "cpu"}}
    assert web.post(url + "/defaults", json=data).json()["defaults"] == data
    assert web.post(url + "/defaults", json={**data, "slurm": {"command": "echo"}}).status_code == 422
    assert web.post(url + "/defaults", json={**data, "slurm": {"account": ";env"}}).status_code == 400
    assert json.loads((tmp_path / "environments.json").read_text())[uid]["port"] == 2211


def test_slurm_resource_endpoint_cache_is_connection_scoped(web, monkeypatch):
    work = web.app.state.workbench
    url = V1 + "/environments/cluster/slurm-resources"
    calls = []

    def call(eid, op, data):
        calls.append((eid, op, data))
        return {"partitions": [], "accounts": ["lab"]}

    monkeypatch.setattr(work, "call", call)
    assert web.get(url).status_code == 400 and not calls
    work.capabilities["cluster"] = {"features": ["slurm_resources"]}
    for _ in range(2):
        assert web.get(url).json()["accounts"] == ["lab"]
    assert calls == [("cluster", "slurm_resources", {})]
    assert web.get(url + "?refresh=true").is_success
    work.capabilities["cluster"] = {"features": ["slurm_resources"]}
    assert web.get(url).is_success
    assert len(calls) == 3
    work.capabilities["other"] = {"features": ["slurm_resources"]}
    assert web.get(url.replace("cluster", "other")).is_success
    assert web.get(url).is_success
    assert len(calls) == 5
    cached = work._slurm_cache
    assert cached is not None
    work._slurm_cache = (cached[0], cached[1], 0, cached[3])
    assert web.get(url).is_success
    assert len(calls) == 6


def test_slurm_choices_persist_only_after_success(web, tmp_path, monkeypatch):
    from matcsg_client.settings import Preferences

    work = web.app.state.workbench
    uid = work.preferences.add_host("one", "login")["id"]
    other = work.preferences.add_host("two", "other")["id"]
    base = f"{V1}/environments/{uid}"
    cpu = {"partition": "compute", "account": "project"}
    gpu = {"partition": "accelerated", "gres": "gpu:a5000:1"}
    defaults = {"execution": "slurm", "slurm": cpu, "gpu_slurm": gpu}
    assert web.post(base + "/defaults", json=defaults).json()["defaults"] == defaults
    assert web.post(base + "/defaults", json={**defaults, "gpu_slurm": {"account": ";env"}}).status_code == 400
    reply = {"node": "node", "job": "123", "visible_gpus": 0, "checks": []}
    monkeypatch.setattr(work, "call", lambda *args: reply)

    def recent():
        hosts = Preferences(tmp_path).environments
        assert "recent_slurm" not in hosts[other]
        return hosts[uid].get("recent_slurm", {})

    def probe(options, confirmed=True):
        return web.post(base + "/probe", json={"confirmed": confirmed, "slurm": options})

    assert probe(cpu, False).status_code == 400 and not recent()
    assert probe(gpu).is_success and not recent()
    assert probe(cpu).is_success and recent() == {"cpu": cpu}
    reply.update(visible_gpus=1, checks=[{"state": "missing", "required": True}])
    assert probe(gpu).is_success and "gpu" not in recent()
    reply.update(checks=[], storage={"shared": False})
    assert probe(gpu).is_success and "gpu" not in recent()
    reply.update(storage={"shared": True})
    assert probe({**gpu, "gres": "gpu:2"}).is_success and "gpu" not in recent()
    assert probe(gpu).is_success and recent() == {"cpu": cpu, "gpu": gpu}
    assert web.post(base + "/defaults", json={**defaults, "slurm": {"partition": "short"}}).is_success
    assert recent() == {"gpu": gpu}


@pytest.mark.parametrize("original_gpu", [True, False])
@pytest.mark.parametrize("mode", ["cpu", "gpu"])
def test_split_legacy_defaults_retains_other_device_history(web, tmp_path, original_gpu, mode):
    """Saving a CPU default must preserve the last GPU choice and vice versa."""
    from matcsg_client.settings import Preferences

    prefs = web.app.state.workbench.preferences
    uid = prefs.add_host("legacy", "login")["id"]
    old = {"partition": "legacy", "memory": "4G", **({"gres": "gpu:1"} if original_gpu else {})}
    prefs.configure(uid, defaults={"execution": "slurm", "slurm": old})
    recent = {"cpu": {"partition": "new"}, "gpu": {"partition": "fast", "gres": "gpu:device:2"}}
    for options in recent.values():
        prefs.remember_slurm(uid, options)
    other = "cpu" if mode == "gpu" else "gpu"
    data = {
        "saved_mode": mode,
        "execution": "slurm",
        "slurm": {"memory": "4G"} if original_gpu else old,
        "gpu_slurm": old if original_gpu else {"memory": "4G"},
    }
    assert web.post(f"{V1}/environments/{uid}/defaults", json=data).is_success
    assert Preferences(tmp_path).environments[uid]["recent_slurm"] == {other: recent[other]}


def test_slurm_submission_remembers_only_accepted_jobs(web, tmp_path, monkeypatch):
    from matcsg_client.settings import Preferences

    work = web.app.state.workbench
    uid = work.preferences.add_host("test", "login")["id"]
    options = {"partition": "gpu", "account": "lab", "gres": "gpu:a5000:1,license:1"}
    data = {"id": uuid4().hex, "settings": {"slurm": {**options, "memory": "8G", "cpus_per_task": 2}}}
    state = {"tasks": [{}]}

    def recent():
        return Preferences(tmp_path).environments[uid].get("recent_slurm", {})

    def submit_error(*args):
        raise RuntimeError("Job not accepted")

    monkeypatch.setattr(work, "call", submit_error)
    with pytest.raises(RuntimeError, match="not accepted"):
        work.submit(uid, "create", data)
    monkeypatch.setattr(work, "call", lambda *args: {})
    monkeypatch.setattr(work.index, "register", lambda *args: None)
    monkeypatch.setattr(work, "refresh", lambda _: {"state": state})
    work.submit(uid, "validate", data)
    work.submit(uid, "create", data)
    assert not recent()
    state["tasks"][0]["job_ids"] = ["100_0", "101_0"]
    work.submit(uid, "create", data)
    assert recent() == {"gpu": options}
    cpu = {"partition": "normal"}
    work.submit(uid, "create", {"id": uuid4().hex, "settings": {"slurm": cpu}})
    assert recent() == {"gpu": options, "cpu": cpu}
    base = f"{V1}/environments/{uid}"
    update = {"execution": "slurm", "slurm": cpu, "gpu_slurm": {}, "saved_mode": "cpu"}
    assert web.post(base + "/defaults", json=update).is_success
    assert recent() == {"gpu": options}

    def read_only(*args):
        raise OSError("Cannot save settings")

    monkeypatch.setattr(work.preferences, "remember_slurm", read_only)
    assert work.submit(uid, "create", data) == {"state": state}
    assert recent() == {"gpu": options}


def test_command_builder_can_be_imported_without_loading_the_server():
    import subprocess
    import sys

    script = (
        "import sys\n"
        "from matcsg_client.installation import installation_plan\n"
        "assert 'matcsg_client.api' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_installation_instructions_are_local_quoted_and_offline(web, monkeypatch, tmp_path):
    import shlex
    import shutil
    import subprocess

    def no_connection(*args):
        pytest.fail("Installation plan tried to contact an agent")

    monkeypatch.setattr(web.app.state.workbench, "call", no_connection)
    url = V1 + "/installation/plan"
    assert web.post(url, json={"features": [], "core": "~/core", "package": "~/core.whl"}).status_code == 400
    directory = str(tmp_path / "my env' $(false)")
    data = {
        "features": [
            "core",
            "pyxtal",
            "tcsp",
            "mattergen",
            "crystalflow",
            "torch_sim",
            "ase",
            "symmetrix",
            "airss",
            "gpu",
            "slurm",
        ],
        "core": directory,
        "package": "~/matcsg/Core.whl",
        "wheelhouse": "~/my wheels",
        "ap_wheel": "/path/site wheel.whl",
        "calculators": {"ase": "/path/MACE.whl"},
        "reuse": ["mattergen"],
    }
    for offline in (True, False):
        response = web.post(url, json={**data, "offline": offline})
        assert response.status_code == 200, response.text
        commands = {item["key"]: item["command"] for item in response.json()["steps"]}
        guide = response.json()["guide"]
        assert guide[0]["phase"] == "tools"
        assert {part["feature"] for part in guide[1:]} == commands.keys()
        external = [part for part in guide if part["feature"] == "mattergen"]
        assert [part["phase"] for part in external] == ["source", "environment", "dependencies", "adapter", "inventory"]
        assert "uv venv" not in external[1]["command"]
        assert "inventory.json" in external[-1]["command"]
        assert "uv pip check" in external[-1]["command"]
        assert shlex.quote(directory) in commands["core"] and "[pyxtal,tcsp]" in commands["core"]
        assert "uv venv" not in commands["mattergen"] and "uv venv" in commands["crystalflow"]
        assert "sha256sum" in commands["mattergen_weights"]
        assert "sha256sum" in commands["crystalflow_weights"]
        assert "site wheel.whl" in commands["airss"] and "MACE.whl" in commands["ase"]
        text = "\n".join(commands.values())
        if offline:
            assert "--no-index" in text and "--offline" in text
            assert "https:" not in text and "git clone" not in text and "curl " not in text
        else:
            assert "git clone" in text and "curl " in text
        if bash := shutil.which("bash"):
            subprocess.run([bash, "-n"], input=text, text=True, check=True)
            for i, part in enumerate(guide, 1):
                assert f"[OK] {i:02d}" in part["command"]
                subprocess.run([bash, "-n"], input=part["command"], text=True, check=True)
                if offline:
                    assert not any(word in part["command"] for word in ("https:", "git clone", "curl "))
    for key, value in [
        ("core", "../outside"),
        ("weights", "/path\nrm"),
        ("mattergen", directory),
        ("sources", "~user/test"),
    ]:
        assert web.post(url, json={**data, key: value}).status_code == 400
    assert not (tmp_path / "my env' $(false)").exists()


def test_installation_guide_environment_check_has_an_unambiguous_success_marker(web, tmp_path):
    import shutil
    import subprocess
    import sys

    bash = shutil.which("bash")
    if not bash or sys.platform != "linux":
        pytest.skip("Linux Bash recipe")
    directory = tmp_path / "my env' $(exit 1)"
    payload = {
        "features": ["mattergen"],
        "core": "~/core",
        "package": "~/core.whl",
        "mattergen": str(directory),
        "reuse": ["mattergen"],
    }
    plan = web.post(V1 + "/installation/plan", json=payload).json()
    guide = plan["guide"]
    assert "python3.12" not in guide[0]["command"]
    assert "core.whl" not in guide[0]["command"]
    assert [s["phase"] for s in guide[-2:]] == ["mattergen_weights", "inventory"]
    command = next(s["command"] for s in guide if s["phase"] == "environment")
    python = directory / "bin/python"
    python.parent.mkdir(parents=True)
    for version in ("3.9", "3.10", "3.11"):
        python.write_text(f"#!/bin/sh\necho Python {version}.7\n")
        python.chmod(0o700)
        result = subprocess.run([bash], input=command, capture_output=True, text=True)
        assert (result.returncode == 0) == (version != "3.9")
        assert ("[OK] 03" in result.stdout) == (version != "3.9")


def test_offline_guide_stops_on_missing_files_and_bad_weights(web, tmp_path, monkeypatch):
    import hashlib
    import shutil
    import subprocess
    import sys

    from matcsg_client.installation import MATTERGEN, MATTERGEN_CONFIG

    bash = shutil.which("bash")
    if not bash or sys.platform != "linux":
        pytest.skip("Linux Bash recipe")
    payload = {
        "features": ["mattergen", "crystalflow"],
        "core": "~/core",
        "package": "~/core.whl",
        "offline": True,
        "sources": str(tmp_path / "sources"),
        "weights": str(tmp_path / "weights"),
        "mattergen_models": ["chemical_system"],
    }
    monkeypatch.setitem(MATTERGEN, "chemical_system", hashlib.sha256(b"fixture").hexdigest())
    monkeypatch.setitem(MATTERGEN_CONFIG, "chemical_system", hashlib.sha256(b"config").hexdigest())
    guide = web.post(V1 + "/installation/plan", json=payload).json()["guide"]

    def verify(phase, expected):
        step = next(s for s in guide if s["phase"] == phase)
        result = subprocess.run([bash], input=step["command"], capture_output=True, text=True)
        assert (result.returncode == 0) == expected
        assert (step["marker"] in result.stdout) == expected

    verify("flow_archive", False)
    for folder in ["CSP-mp-20", "DNG-mp-20", "CSP-mp-calypso-60", "DNG-mp-20-Ef"]:
        (tmp_path / "weights/ckpt-v1.0.0" / folder).mkdir(parents=True)
    # Empty directories are not installed models.
    verify("flow_archive", False)
    verify("flow_weights", False)
    verify("mattergen_weights", False)
    source = tmp_path / "sources/mattergen/checkpoints/chemical_system"
    model = tmp_path / "weights/chemical_system"
    for folder in (source, model):
        folder.mkdir(parents=True)
        (folder / "config.yaml").write_text("config")
    (model / "checkpoints").mkdir()
    checkpoint = model / "checkpoints/last.ckpt"
    checkpoint.write_bytes(b"truncated")
    verify("mattergen_weights", False)
    assert checkpoint.read_bytes() == b"truncated"
    checkpoint.write_bytes(b"fixture")
    verify("mattergen_weights", True)


def test_new_environment_features_and_confirmation_are_guarded(web, monkeypatch):
    work = web.app.state.workbench
    calls = []
    monkeypatch.setattr(work, "call", lambda eid, op, data: calls.append((eid, op, data)) or {})
    base = V1 + "/environments/site"
    entry = {"name": "p", "kind": "model", "mode": "ase", "paths": {"model": "/test.model"}}
    work.capabilities["site"] = {"features": []}
    assert web.get(base + "/generators").status_code == 400
    assert web.get(base + "/registrations").status_code == 400
    assert web.post(base + "/diagnostics", json={}).status_code == 400
    data: dict = dict(_demo(), environment="site")
    data["settings"]["generation"] = {"name": "pyxtal", "mode": "formula", "parameters": {"max_count": 9}}
    assert web.post(V1 + "/experiments/validate", json=data).status_code == 400
    work.capabilities["site"] = {"features": ["diagnostics", "generator_forms", "registrations"]}
    payload = {"entry": entry, "confirmed": False, "preview": "a"}
    assert web.post(base + "/registrations", json=payload).status_code == 400
    assert not calls
    assert web.post(base + "/registrations/preview", json={"entry": entry}).status_code == 200
    assert web.post(base + "/registrations", json={**payload, "confirmed": True}).status_code == 200
    assert web.post(base + "/diagnostics", json={"deep": True}).status_code == 200
    assert web.get(base + "/generators").status_code == 200
    assert web.get(base + "/registrations").status_code == 200
    assert [op for _, op, _ in calls] == [
        "registration_preview",
        "registration_save",
        "diagnostics",
        "generators",
        "registrations",
    ]
    assert web.post(V1 + "/experiments/validate", json=data).status_code == 200
    assert calls[-1][2]["settings"]["generation"] == data["settings"]["generation"]


def test_unfinished_draft_bound_to_selected_interpreter(web):
    prefs = web.app.state.workbench.preferences
    uid = prefs.add_host("cluster", "example")["id"]
    url = f"{V1}/environments/{uid}/draft"
    draft = {
        "uid": uuid4().hex,
        "settings": {"name": "A"},
        "step": 2,
        "target": {"generator": "mattergen"},
        "tasks": [{"text": "Li O"}],
    }
    assert web.post(url, json=draft).status_code == 200
    assert web.get(url).json() == draft
    prefs.configure(uid, directory="~/other")
    assert web.get(url).json() is None
    prefs.configure(uid, directory="")
    assert web.get(url).json() == draft
    assert web.post(url, json={}).status_code == 200
    assert web.get(url).json() is None
    assert web.post(url, json={"command": "bad"}).status_code == 400


@pytest.mark.parametrize(
    "field,value",
    [("candidate_timeout", 0), ("max_running_time", 0), ("chunk_size", -2), ("chunk_size", 1.5)],
)
def test_demo_rejects_invalid_resource_settings(web, field, value):
    data = _demo()
    data["settings"]["options"][field] = value
    assert web.post(V1 + "/experiments/validate", json=data).status_code in (400, 422)


def test_demo_checks_the_requested_budget_and_preserves_it_in_reports(web):
    data = _demo()
    data["settings"].update(workers=2)
    data["settings"]["relaxation"].update(omp_num_threads=2, mkl_num_threads=4)
    url = V1 + "/experiments/validate"
    resources = web.post(url, json=data).json()["resources"]
    assert resources["threads"] == 4 and resources["concurrent"] == 2
    assert web.post(url, json={**data, "cpu_budget": 7}).status_code == 400
    data["settings"]["relaxation"]["device"] = "cuda"
    assert web.post(url, json=data).status_code == 400
    data["settings"]["workers"] = 1
    data["cpu_budget"] = 8
    checked = web.post(url, json=data).json()
    assert checked["resources"]["uses_cuda"]
    assert (
        web.post(V1 + "/experiments", json={**data, "cpu_budget": 9, "preview": checked["preview"]}).status_code == 400
    )
    path = _submit(web, data)
    report = web.get(path + "/resources").json()
    assert report["budget"]["threads"] == 4 and report["budget"]["concurrent"] == 1
    assert report["total"]["uses_gpu"]
    assert report["total"]["current"]["cpus"] in (4, None)


def test_personal_budget_requires_agent_support_and_stays_out_of_legacy_payloads(web, monkeypatch):
    work = web.app.state.workbench
    calls = []
    monkeypatch.setattr(work, "call", lambda eid, op, data: calls.append(data) or {"id": data["id"]})
    work.capabilities["site"] = {"features": []}
    data = dict(_demo(), environment="site")
    url = V1 + "/experiments/validate"
    assert web.post(url, json=data).status_code == 200
    assert "cpu_budget" not in calls[0]
    for invalid in (False, 0, -1, 2.5):
        assert web.post(url, json={**data, "cpu_budget": invalid}).status_code == 422
    assert web.post(url, json={**data, "cpu_budget": 8}).status_code == 400
    assert len(calls) == 1
    work.capabilities["site"]["features"].append("cpu_budget")
    assert web.post(url, json={**data, "cpu_budget": 8}).status_code == 200
    assert calls[-1]["cpu_budget"] == 8 and calls[-1]["settings"] == data["settings"]


def test_demo_rejects_unbounded_chunk_time_and_unsupported_requests(web):
    url = V1 + "/experiments/validate"
    data = _demo()
    data["settings"]["options"].update(candidate_timeout=1e308, chunk_size=2)
    assert web.post(url, json=data).status_code == 400
    data = _demo()
    data["settings"]["slurm"] = {"cpus_per_task": 2}
    assert web.post(url, json=data).status_code == 400


def test_trial_api_requires_feature_and_strict_budgets(web, monkeypatch):
    work = web.app.state.workbench
    calls = []

    def respond(environment, op, data):
        calls.append((environment, op, data))
        return {"status": "RUNNING"}

    monkeypatch.setattr(work, "call", respond)
    data = {**_demo(), "environment": "site", "seconds": 20}
    data["settings"]["optimization"] = {"cpu_budget": 4}
    path = V1 + "/calibrations"
    assert web.post(path, json=data).status_code == 400
    assert (
        web.post(V1 + "/experiments/validate", json={k: v for k, v in data.items() if k != "seconds"}).status_code
        == 400
    )
    work.capabilities["site"] = {"features": ["auto_optimize"]}
    for bad in (True, -1, 0, "20", 86401):
        assert web.post(path, json={**data, "seconds": bad}).status_code == 422
    assert not calls
    assert web.post(path, json=data).is_success
    base = path + "/" + data["id"]
    assert web.get(base + "/status?environment=site").is_success
    assert web.get(base + "/results?environment=site&offset=100").is_success
    assert web.post(base + "/cancel?environment=site").is_success
    assert [c[1] for c in calls] == [
        "calibration_start",
        "calibration_status",
        "calibration_results",
        "calibration_cancel",
    ]
    assert calls[0][2]["settings"]["optimization"] == {"cpu_budget": 4, "gpu_budget": 0}
    assert len(work.index.list()) == 0


def test_desktop_ssh_is_opt_in_and_does_not_change_remote_requests(web, tmp_path, monkeypatch):
    from matcsg_client.connections.desktop import SshError
    from matcsg_client.settings import Preferences

    work = web.app.state.workbench
    host = work.preferences.add_host("Lab", "lab")
    temporary = work.preferences.add_host("Trial", "trial", temporary=True)
    path = V1 + "/environments/" + host["id"]
    login = {"attempt": uuid4().hex, "silent": True}
    assert "desktop_ssh" not in web.get(V1 + "/environments").json()
    assert web.post(path + "/check", json=login).status_code == 400
    work.desktop_ssh = True
    assert web.get(V1 + "/environments").json()["desktop_ssh"]
    assert web.get(path + "/connection").json()["connected"] is False
    assert web.post(path + "/connection/cancel", json={"attempt": "bad"}).status_code == 422
    assert web.post(path + "/connection/cancel", json={"attempt": login["attempt"]}).is_success
    assert web.post(path + "/check", json=login).json()["ssh_error"] == "cancelled"
    assert web.post(path + "/check", json=dict(login, direct_agent=True)).status_code == 400
    assert web.post(path + "/check", json=dict(login, directory="/tmp")).status_code == 400
    assert web.post(V1 + "/environments/" + temporary["id"] + "/check", json=login).status_code == 400
    settings = {"language": "en", "environment": host["id"], "theme": "dark"}
    assert web.post(V1 + "/preferences", json=dict(settings, auto_connect=False, auto_reconnect=False)).is_success
    assert web.post(V1 + "/preferences", json=settings).is_success
    assert Preferences(tmp_path).settings == dict(settings, auto_connect=False, auto_reconnect=False)
    for route in ("check", "discover", "connection/cancel"):
        data = {"attempt": login["attempt"], "password": "not-a-real-password"}
        response = web.post(path + "/" + route, json=data)
        assert response.status_code == 422 and "not-a-real-password" not in response.text

    calls = []

    def call(op, data, *, login):
        assert login.theme == "dark" and login.language == "en"
        calls.append((op, data, login.silent))
        raise SshError("authentication")

    monkeypatch.setattr(work.session(host["id"]), "call", call)
    response = web.post(path + "/check", json=login)
    assert response.status_code == 502 and response.json()["ssh_error"] == "authentication"
    assert web.post(path + "/discover", json={"attempt": uuid4().hex}).status_code == 502
    assert calls == [("check", {"restart": True}, True), ("discover", {}, False)]
    for file in tmp_path.rglob("*"):
        if file.is_file():
            assert b"not-a-real-password" not in file.read_bytes()


def test_experiment_position_and_recycle_http_contract(web):
    root = V1 + "/experiments"
    data = _demo(count=1)
    url = _submit(web, data)
    for _ in range(3):
        web.get(url + "/status").raise_for_status()
    result = web.get(url + "/results?task=Si&composition=Si").json()["rows"][0]
    assert web.get(url + "/view").json()["view"] is None
    view = {
        "task": "Si",
        "composition": "Si",
        "tab": "viewer",
        "top_n": 25,
        "viewer_repeat": 2,
        "viewer_frame": 0,
        "viewer_metric": "volume",
        "selection": {k: result[k] for k in ("task", "attempt", "checksum")},
    }
    assert web.post(url + "/view", json=view).is_success
    assert web.get(url + "/view").json()["candidate_id"] == result["id"]
    assert web.get(url + "/view").json()["view"]["viewer_metric"] == "volume"
    assert web.post(url + "/view", json={**view, "viewer_frame": 5000}).status_code == 422
    assert web.post(url + "/view", json={**view, "viewer_repeat": 0}).status_code == 422
    assert web.post(url + "/view", json={**view, "task": "NaCl"}).status_code == 400
    assert web.post(url + "/view", json={**view, "tab": "unsupported"}).status_code == 422
    batch = {"environment": "demo", "ids": [data["id"]]}
    assert web.post(root + "/trash", json=batch).is_success
    assert web.get(root).json() == []
    assert web.get(root + "?trashed=true").json()[0]["trashed_at"]
    assert web.post(url + "/purge/preview").status_code == 400
    assert web.post(url + "/purge", json={"path": "forbidden"}).status_code == 422
    assert web.post(root + "/restore", json=batch).is_success
    assert web.get(url + "/view").json()["candidate_id"] == result["id"]
    assert web.get(root).json()[0]["id"] == data["id"]


def test_crystal_parameters_and_target_tasks_survive_transport(web, monkeypatch):
    work = web.app.state.workbench
    calls = []

    def call(eid, op, data):
        calls.append((eid, op, data))
        return {"id": data.get("id"), "mock": True}

    monkeypatch.setattr(work, "call", call)
    features = ["generator_forms", "composition_layout"]
    work.capabilities["site"] = {"features": features}
    url = V1 + "/experiments/validate"
    lookup = V1 + "/environments/site/pyxtal-symmetry?space_group=225&hall_number=523"
    data = dict(_demo(backend=None), environment="site")
    params = {
        "space_group": 225,
        "seed": 2718,
        "hall_number": None,
        "conventional": False,
        "lattice": dict(a=5.64, b=5.64, c=5.64, alpha=90, beta=90, gamma=90),
        "sites": {"Na": [{"wyckoff": "4a", "coords": [0, 0, 0]}], "Cl": [{"wyckoff": "4b"}]},
        "element_pairs": [{"elements": ["Na", "Cl"], "distance": 2.4}],
    }
    settings = data["settings"]
    settings["formulas"] = ["NaCl"]
    settings["generation"] = {"name": "pyxtal", "mode": "formula", "parameters": params}
    assert web.get(lookup).status_code == 400
    assert web.post(url, json=data).status_code == 400
    assert not calls
    features.append("generator_targets")
    assert web.get(lookup.replace("523", "531")).status_code == 422
    assert web.get(lookup).status_code == 200
    assert calls[-1] == ("site", "pyxtal_symmetry", {"space_group": 225, "hall_number": 523})
    assert web.post(url, json=data).status_code == 200
    assert calls[-1][-1]["settings"] == settings
    for bad in [{"K": [{"wyckoff": "4b", "hidden": True}]}, {"K": [{"wyckoff": "4a", "coords": [True, 0, 0]}]}]:
        bad_params = {**params, "sites": bad}
        bad_config = {**settings["generation"], "parameters": bad_params}
        assert web.post(url, json={**data, "settings": {**settings, "generation": bad_config}}).status_code == 422
    assert len(calls) == 2
    settings.pop("formulas")
    settings["generation"] = {
        "name": "mattergen",
        "mode": "property",
        "model_id": "chemical_system_energy_above_hull",
        "parameters": {"record_trajectories": True, "diffusion_guidance_factor": 1.5},
        "tasks": [
            {
                "task_id": "a",
                "generation_mode": "property",
                "conditions": {"elements": ["Li", "O"], "energy_above_hull": 0.05},
            }
        ],
    }
    features.pop()
    assert web.post(url, json=data).status_code == 400
    assert len(calls) == 2
    features.append("generator_targets")
    assert web.post(url, json=data).status_code == 200
    assert calls[-1][-1]["settings"] == settings
    result = web.post(V1 + "/templates", json={"name": "joint", "value": settings})
    assert result.status_code == 200 and result.json()["joint"] == settings


def test_mattergen_installation_only_downloads_selected_official_models(web):
    from matcsg_client.installation import MATTERGEN

    url = V1 + "/installation/plan"
    data = {"features": ["mattergen"], "core": "~/core", "package": "~/core.whl"}
    for invalid in [[], ["other"], ["dft_band_gap;exit"]]:
        assert web.post(url, json={**data, "mattergen_models": invalid}).status_code == 400
    assert len(MATTERGEN) == 9
    for models in [["dft_band_gap"], list(MATTERGEN)]:
        result = web.post(url, json={**data, "mattergen_models": models})
        assert result.status_code == 200, result.text
        steps = {s["key"]: s["command"] for s in result.json()["steps"]}
        command = steps["mattergen_weights"]
        for name, sha in MATTERGEN.items():
            assert (sha in command) == (name in models)
            assert (f"weights[{name}]=" in command) == (name in models)
        assert 'git -C "$project" lfs pull --include="$rel" --exclude=""' in command
        assert f"matcsg_generators-{__version__}" in steps["mattergen"]


def test_crystalflow_archive_uses_private_files_without_clobbering(web, tmp_path, monkeypatch):
    import hashlib
    import shutil
    import subprocess
    from zipfile import ZipInfo

    from matcsg_client import installation

    bash = shutil.which("bash")
    if not bash or not shutil.which("unzip") or not shutil.which("sha256sum"):
        pytest.skip("Needs the Linux installation tools")
    root = tmp_path / "private weights"
    root.mkdir()
    archive = root / "ckpt-v1.0.0.zip"
    members = {"CSP-mp-20/hparams.yaml": b"official", "DNG-mp-20-Ef/prop_scalers.pt": b"scaler"}
    with ZipFile(archive, "w") as package:
        for name, payload in members.items():
            item = ZipInfo("ckpt-v1.0.0/" + name)
            item.external_attr = 0o100664 << 16
            package.writestr(item, payload)
        package.writestr("ckpt-v1.0.0/CSP-mp-20/ignored", b"other")
    monkeypatch.setattr(installation, "CRYSTALFLOW_ZIP", hashlib.sha256(archive.read_bytes()).hexdigest())
    monkeypatch.setattr(
        installation, "CRYSTALFLOW_FILES", {k: hashlib.sha256(v).hexdigest() for k, v in members.items()}
    )
    data = {
        "features": ["crystalflow"],
        "core": "~/core",
        "package": "~/core.whl",
        "weights": str(root),
        "offline": True,
    }
    result = web.post(V1 + "/installation/plan", json=data)
    assert result.status_code == 200, result.text
    recipe = next(item for item in result.json()["steps"] if item["key"] == "crystalflow_weights")
    command = "umask 002\n" + recipe["command"]
    subprocess.run([bash], input=command, text=True, check=True)
    model = root / "ckpt-v1.0.0"
    assert not (model / "CSP-mp-20/ignored").exists()
    assert not any(p.stat().st_mode & 0o022 for p in model.rglob("*"))
    for name, payload in members.items():
        target = model / name
        assert target.read_bytes() == payload
        assert target.stat().st_nlink == 1
    original = model / "CSP-mp-20/hparams.yaml"
    original.write_bytes(b"user's existing configuration")
    assert subprocess.run([bash], input=command, text=True).returncode != 0
    assert original.read_bytes() == b"user's existing configuration"


def test_shared_registration_requires_capability_and_confirmation(web, monkeypatch):
    work = web.app.state.workbench
    calls = []
    monkeypatch.setattr(work, "call", lambda eid, op, data: calls.append((eid, op, data)) or {})
    features = ["registrations"]
    work.capabilities["site"] = {"features": features}
    url = V1 + "/environments/site/registrations"
    entry = {
        "kind": "mattergen",
        "mode": "shared",
        "name": "family",
        "paths": {
            "source_root": "~/packages/mattergen",
            "environment": "~/matcsg-envs/mattergen",
            "environment_file": "~/matcsg-envs/mattergen/inventory.json",
            "model_root": "~/packages/mattergen/model",
        },
    }
    save = {"entry": entry, "preview": "checked", "confirmed": True}
    assert web.post(url + "/preview", json={"entry": entry}).status_code == 400
    assert web.post(url, json=save).status_code == 400
    features.append("shared_generator_profiles")
    assert web.post(url, json={**save, "confirmed": False}).status_code == 400
    assert not calls
    assert web.post(url + "/preview", json={"entry": entry}).is_success
    assert web.post(url, json=save).is_success
    assert calls == [("site", "registration_preview", {"entry": entry}), ("site", "registration_save", save)]


@pytest.mark.parametrize("kind", ["mattergen", "crystalflow"])
def test_new_model_roots_verify_skip_and_clean_only_private_downloads(web, tmp_path, monkeypatch, kind):
    """Run the real Bash guide with tiny local artifacts and no network access."""
    import hashlib
    import os
    import shutil
    import subprocess

    from matcsg_client import installation

    bash = shutil.which("bash")
    if not bash or not shutil.which("unzip") or not shutil.which("sha256sum"):
        pytest.skip("Needs the Linux installation tools")
    sources = tmp_path / "source folders"
    root = sources / kind / ("checkpoints" if kind == "mattergen" else "ckpt-v1.0.0")
    tools = tmp_path / "tools"
    tools.mkdir()
    curl = tools / "curl"
    curl.write_text('#!/bin/bash\necho call >> "$CALLS"\ncp "$FILE" "${!#}"\n')
    curl.chmod(0o700)
    log, download = tmp_path / "calls", tmp_path / "download"
    env = {**os.environ, "PATH": str(tools) + os.pathsep + os.environ["PATH"], "CALLS": str(log), "FILE": str(download)}
    model = "chemical_system"
    if kind == "mattergen":
        source = sources / kind / "checkpoints" / model
        source.mkdir(parents=True)
        (source / "config.yaml").write_text("configuration")
        member = model + "/checkpoints/last.ckpt"
        download.write_bytes(b"weights")
        monkeypatch.setitem(installation.MATTERGEN, model, hashlib.sha256(b"weights").hexdigest())
        monkeypatch.setitem(installation.MATTERGEN_CONFIG, model, hashlib.sha256(b"configuration").hexdigest())
        git = tools / "git"
        git.write_text(f"#!/bin/bash\n[[ $3 = rev-parse ]] || exit 1\necho {installation.EXTERNAL[kind][2]}\n")
        git.chmod(0o700)
    else:
        member = "CSP-mp-20/release.ckpt"
        with ZipFile(download, "w") as package:
            package.writestr("ckpt-v1.0.0/" + member, b"weights")
        monkeypatch.setattr(installation, "CRYSTALFLOW_ZIP", hashlib.sha256(download.read_bytes()).hexdigest())
        monkeypatch.setattr(installation, "CRYSTALFLOW_FILES", {member: hashlib.sha256(b"weights").hexdigest()})
    original = download.read_bytes()
    base = {
        "features": [kind],
        "core": "~/core",
        "package": "~/core.whl",
        "mattergen_models": [model],
        "sources": str(sources),
        "purpose": "weights",
    }
    url = V1 + "/installation/plan"

    def commands(data):
        result = web.post(url, json=data)
        assert result.is_success, result.text
        return next(step["command"] for step in result.json()["steps"] if step["key"] == kind + "_weights")

    command = commands(base)
    # A full new client request also contains the separate relaxation weight directory.
    assert commands({**base, "weights": "~/relax", "model_roots": {kind: str(root)}}) == command
    assert web.post(url, json={**base, "model_roots": {kind: "../bad"}}).status_code == 400

    def run(success):
        result = subprocess.run([bash], env=env, input=command, text=True, capture_output=True)
        assert (result.returncode == 0) == success, result.stderr
        assert not any(p.name.startswith(".weights.") or ".ckpt." in p.name for p in root.rglob("*"))
        assert not list(root.glob("*.zip"))

    download.write_bytes(b"incomplete download")
    run(False)
    checkpoint = root / member
    assert not checkpoint.exists()
    download.write_bytes(original)
    run(True)
    assert checkpoint.read_bytes() == b"weights"
    signature = checkpoint.stat().st_ino
    run(True)
    assert checkpoint.stat().st_ino == signature
    checkpoint.write_bytes(b"local changes")
    run(False)
    assert checkpoint.read_bytes() == b"local changes"
    assert log.read_text().splitlines() == ["call", "call"]
    # A complete legacy or saved copy takes precedence over an incomplete download.
    for folder in [sources / kind / "model", tmp_path / "saved"]:
        legacy = folder / member
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(b"weights")
        if kind == "mattergen":
            (folder / model / "config.yaml").write_text("configuration")
        name = member.split("/")[0]
        dirs = {name: str(folder / name)} if folder.name == "saved" else {}
        command = commands({**base, "model_dirs": dirs, "verify_only": True})
        assert "curl " not in command and "mkdir " not in command
        run(True)
        command = commands({**base, "model_dirs": dirs})
        run(True)
        legacy.unlink()
    assert checkpoint.read_bytes() == b"local changes"
    assert log.read_text().splitlines() == ["call", "call"]
    if kind == "crystalflow":
        renamed = checkpoint.rename(checkpoint.with_name("renamed.ckpt"))
        command = commands(base)
        run(False)
        assert not checkpoint.exists() and renamed.read_bytes() == b"local changes"
        renamed.write_bytes(b"weights")
        run(True)
        checkpoint.write_bytes(b"weights")
        run(False)
        assert renamed.read_bytes() == checkpoint.read_bytes() == b"weights"
        assert log.read_text().splitlines() == ["call", "call"]


def test_project_discovery_is_read_only_and_version_gated(web, monkeypatch):
    work = web.app.state.workbench
    calls = []
    monkeypatch.setattr(work, "call", lambda eid, op, data: calls.append((eid, op, data)) or {})
    features = ["registrations", "shared_generator_profiles"]
    work.capabilities["site"] = {"features": features}
    url = V1 + "/environments/site/registrations"
    inputs = {"kind": "mattergen", "source_root": "~/packages/mattergen", "environment": "~/matcsg-envs/mattergen"}
    paths = {key: value for key, value in inputs.items() if key != "kind"}
    entry = {
        "kind": "mattergen",
        "mode": "shared",
        "name": "family",
        "paths": {**paths, "environment_file": "~/env.json", "model_root": "~/packages/mattergen/model"},
        "model_dirs": {"mattergen_base": "~/packages/mattergen/checkpoints/mattergen_base"},
    }
    assert web.post(url + "/discover", json=inputs).status_code == 400
    assert web.post(url + "/preview", json={"entry": entry}).status_code == 400
    assert web.post(url, json={"entry": entry, "confirmed": True, "preview": "a"}).status_code == 400
    assert not calls
    features.append("generator_project_discovery")
    assert web.post(url + "/discover", json={**inputs, "kind": "other"}).is_error
    assert web.post(url + "/discover", json={**inputs, "execute": True}).is_error
    assert web.post(url + "/discover", json=inputs).is_success
    assert calls == [("site", "registration_discover", inputs)]
    assert web.post(url + "/preview", json={"entry": entry}).is_success
    assert calls[-1] == ("site", "registration_preview", {"entry": entry})


def test_project_repair_steps_are_independent(web):
    url = V1 + "/installation/plan"
    data = {
        "core": "~/core",
        "package": "~/core.whl",
        "features": ["mattergen"],
        "projects": {"mattergen": "~/my project"},
        "mattergen": "~/existing environment",
    }
    for purpose in ["adapter", "inventory", "source"]:
        plan = web.post(url, json={**data, "purpose": purpose}).json()
        assert [part["phase"] for part in plan["guide"]] == [purpose]
        command = plan["guide"][0]["command"]
        assert ("inventory.json" in command) == (purpose == "inventory")
        assert ("--no-deps" in command) == (purpose == "adapter")
        assert ("git clone" in command) == (purpose == "source")
        assert ("my project" in command) == (purpose == "source")
        assert ("existing environment" in command) == (purpose != "source")
        assert "uv venv" not in command and "curl " not in command
    assert web.post(url, json={**data, "purpose": "weights", "features": ["mattergen", "crystalflow"]}).is_error


@pytest.mark.parametrize("method", ["lfs", "direct"])
def test_mattergen_guide_only_replaces_matching_pointer(web, tmp_path, monkeypatch, method):
    """Exercise the copy-only guide using a local Git pointer and simulated transfer."""
    import hashlib
    import os
    import shutil
    import subprocess

    from matcsg_client import installation

    bash = shutil.which("bash")
    if not bash or not shutil.which("sha256sum"):
        pytest.skip("Linux Bash recipe")
    root = tmp_path / "project"
    name = "mattergen_base"
    folder = root / "checkpoints" / name
    (folder / "checkpoints").mkdir(parents=True)
    (folder / "config.yaml").write_bytes(b"configuration")
    weight = folder / "checkpoints/last.ckpt"
    digest = hashlib.sha256(b"artifact").hexdigest()
    monkeypatch.setitem(installation.MATTERGEN, name, digest)
    monkeypatch.setitem(installation.MATTERGEN_CONFIG, name, hashlib.sha256(b"configuration").hexdigest())
    pointer = f"version https://git-lfs.github.com/spec/v1\noid sha256:{digest}\nsize 8\n".encode()
    (root / "pointer").write_bytes(pointer)
    tools = tmp_path / "tools"
    tools.mkdir()
    git = tools / "git"
    git.write_text(
        "#!/bin/bash\n"
        "if [[ $1 == lfs && $2 == version ]]; then exit 0; fi\n"
        'case "$3" in\n'
        f"  rev-parse) echo {installation.EXTERNAL['mattergen'][2]};;\n"
        '  show) cat "$2/pointer";;\n'
        '  lfs) echo "$*" >> "$CALLS"; printf artifact > "$WEIGHT";;\n'
        "  *) exit 1;;\nesac\n"
    )
    git.chmod(0o700)
    curl = tools / "curl"
    curl.write_text('#!/bin/bash\necho curl >> "$CALLS"\nprintf artifact > "${!#}"\n')
    curl.chmod(0o700)
    log = tmp_path / "calls"
    env = {**os.environ, "PATH": str(tools) + os.pathsep + os.environ["PATH"], "CALLS": str(log), "WEIGHT": str(weight)}
    data = {
        "core": "~/core",
        "package": "~/core.whl",
        "features": ["mattergen"],
        "projects": {"mattergen": str(root)},
        "purpose": "weights",
        "mattergen_models": [name],
        "mattergen_download": method,
    }
    guide = web.post(V1 + "/installation/plan", json=data).json()["guide"]
    assert len(guide) == 1
    command = guide[0]["command"]
    weight.write_bytes(pointer + b"unexpected")
    assert subprocess.run([bash], env=env, input=command, text=True).returncode != 0
    assert weight.read_bytes() == pointer + b"unexpected" and not log.exists()
    weight.write_bytes(pointer)
    for _ in range(2):
        subprocess.run([bash], env=env, input=command, text=True, check=True)
        assert weight.read_bytes() == b"artifact"
    assert len(log.read_text().splitlines()) == 1
    if method == "lfs":
        assert "lfs pull --include=checkpoints/mattergen_base/checkpoints/last.ckpt --exclude=" in log.read_text()
    else:
        assert log.read_text().strip() == "curl"
