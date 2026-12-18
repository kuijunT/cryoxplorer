"""Exercise the private HTTP boundary without importing the Linux scientific package."""

import base64
import csv
import io
import json
import secrets
from uuid import uuid4
from zipfile import ZipFile

import pytest
from cryox_client.api import create_app
from fastapi.testclient import TestClient

BASE = "http://127.0.0.1:8191"
V1 = "/api/v1"


@pytest.fixture
def web(tmp_path):
    token = secrets.token_urlsafe()
    app = create_app(tmp_path, token, 8191)
    headers = {"x-cryox-session": token, "origin": BASE, "x-cryox-csrf": "1"}
    with TestClient(app, base_url=BASE, headers=headers) as client:
        yield client


def _demo(name="Si · trial", count=3, backend="symmetrix"):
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
    from cryox_client.settings import Preferences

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
        ({"x-cryox-session": "wrong"}, 401),
        ({"x-cryox-csrf": "0"}, 403),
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
    del web.headers["x-cryox-session"]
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
    assert web.headers["x-cryox-session"] not in events.text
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


def test_installation_instructions_are_local_quoted_and_offline(web, monkeypatch, tmp_path):
    import shlex
    import shutil
    import subprocess

    def no_connection(*args):
        pytest.fail("Installation plan tried to contact an agent")

    monkeypatch.setattr(web.app.state.workbench, "call", no_connection)
    url = V1 + "/installation/plan"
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
        "package": "~/cryox/Core.whl",
        "wheelhouse": "~/my wheels",
        "ap_wheel": "/path/site wheel.whl",
        "calculators": {"ase": "/path/MACE.whl"},
        "reuse": ["mattergen"],
    }
    for offline in (True, False):
        response = web.post(url, json={**data, "offline": offline})
        assert response.status_code == 200, response.text
        commands = {item["key"]: item["command"] for item in response.json()["steps"]}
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
    for key, value in [
        ("core", "../outside"),
        ("weights", "/path\nrm"),
        ("mattergen", directory),
        ("sources", "~user/test"),
    ]:
        assert web.post(url, json={**data, key: value}).status_code == 400
    assert not (tmp_path / "my env' $(false)").exists()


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
    data = dict(_demo(), environment="site")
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
