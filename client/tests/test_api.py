"""Exercise the private HTTP boundary without importing the Linux scientific package."""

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
