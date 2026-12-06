import json
import signal
import subprocess
import sys
import time

import yaml

from cryoxplorer import cli, records, workflow
from cryoxplorer.relaxation.config import RelaxationConfig
from cryoxplorer.slurm.execution import SlurmOptions, submit


def test_task_cli_local_resume_status_and_slurm_dry_run(task_setup, tmp_path, fake_ap, capsys):
    create, calls, _, task_file = task_setup
    unused = create(ids=("one", "two"))
    run = tmp_path / "cli-run"
    assert (
        cli.main(
            [
                "run",
                "--task-config",
                str(task_file),
                "--workers",
                "2",
                "--run-dir",
                str(run),
                "--output-dir",
                str(tmp_path / "cli-outputs"),
                "--no-progress",
            ]
        )
        == 0
    )
    execution = json.loads((run / "local-execution.json").read_text())
    assert {r["task_id"] for r in execution["results"]} == {"one", "two"}
    assert all("formula" not in r for r in execution["results"])
    assert sorted(calls.read_text().splitlines()) == ["one", "two"]
    assert cli.main(["resume", str(run), "--workers", "2", "--no-progress"]) == 0
    assert len(calls.read_text().splitlines()) == 2
    capsys.readouterr()
    assert cli.main(["status", str(run), "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert {r["task_id"] for r in status["tasks"]} == {"one", "two"}
    commands = submit(unused, 2, SlurmOptions(), dry_run=True)
    assert len(commands) == 1 and "--array=0-1%2" in commands[0]
    assert not fake_ap[1].exists()


def test_cli_task_entry_rejects_ambiguous_flags(task_setup, tmp_path):
    create, _, _, task_file = task_setup
    create()
    assert (
        cli.main(
            [
                "run",
                "--task-config",
                str(task_file),
                "--generator",
                "airss",
                "--run-dir",
                str(tmp_path / "must-not-exist"),
            ]
        )
        == 1
    )
    assert not (tmp_path / "must-not-exist").exists()


def test_airss_task_seed_search_stays_formula_constrained(tmp_path, fake_ap):
    path = tmp_path / "airss-tasks.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "generator": "airss",
                "tasks": [
                    {"task_id": "independent-seed", "generation_mode": "formula", "conditions": {"formula": "Si"}}
                ],
            }
        )
    )
    root = workflow.prepare_run(
        tmp_path / "run",
        RelaxationConfig("ase", "ase:fake"),
        workflow.RunOptions(num_structures=2),
        task_config=path,
        generate_only=True,
        ap_executable=str(fake_ap[0]),
        output_dir=tmp_path / "output",
    )
    result = workflow.run_task(root, "independent-seed")
    assert (result["status"], result["generated"]) == ("DONE", 2)
    rows = records.candidate_records(root / "independent-seed")
    assert all(r["composition"] == {"Si": 1} for r in rows)
    assert all(r["candidate_id"].startswith("Si-") for r in rows)
    assert all(json.loads(line)["operation"] == "search" for line in fake_ap[1].read_text().splitlines())


def test_task_and_formula_stores_can_coexist(task_setup, tmp_path, fake_ap):
    create, _, _, task_file = task_setup
    create(ids=("Si",))
    output = tmp_path / "shared-output"
    task = workflow.prepare_run(
        tmp_path / "tasks-run",
        RelaxationConfig("ase", "ase:fake"),
        task_config=task_file,
        generate_only=True,
        output_dir=output,
    )
    formula = workflow.prepare_run(
        tmp_path / "formula-run",
        RelaxationConfig("ase", "ase:fake"),
        workflow.RunOptions(num_structures=1),
        formulas=["Si"],
        generate_only=True,
        ap_executable=str(fake_ap[0]),
        output_dir=output,
    )
    assert workflow.run_task(task, "Si")["status"] == "DONE"
    assert workflow.run_formula(formula, "Si")["status"] == "DONE"
    assert (output / "tasks/Si/generation").is_dir() and (output / "Si/generation").is_dir()
    assert records.read_run(task)["schema_version"] == 4
    assert records.read_run(formula)["schema_version"] == 3
    assert workflow.run_formula(formula, "Si")["generated"] == 1


def test_task_sigterm_preserves_commit_and_replays_pending(task_setup, fake_ap, tmp_path, monkeypatch):
    create, calls, _, _ = task_setup
    root = create(compositions=["Li2O", "LiO", "Li4O2"], generate_only=False, chunk_size=3)
    marker = tmp_path / "ready"
    monkeypatch.setenv("FAKE_MODE", "interrupt")
    monkeypatch.setenv("FAKE_MARKER", str(marker))
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "cryoxplorer.worker", str(root), "--index", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists()
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=15)
        assert process.returncode == 130, output
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    (first,) = records.candidate_records(root / "sample-001")
    path = root / "sample-001/records/a00000001.json"
    original = path.read_bytes()
    assert first["status"] == "CONVERGED"
    monkeypatch.setenv("FAKE_MODE", "good")
    assert workflow.run_task(root, "sample-001")["converged"] == 3
    assert path.read_bytes() == original and calls.read_text().splitlines() == ["sample-001"]
    ap_calls = [json.loads(line) for line in fake_ap[1].read_text().splitlines()]
    assert [row["attempts"] for row in ap_calls] == [[1, 2, 3], [2, 3]]
