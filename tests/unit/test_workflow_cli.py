import json

import pytest

from cryoxplorer import cli
from cryoxplorer.records import read_run


def test_cli_runs_and_resumes_one_workflow(tmp_path, fake_ap):
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    model = tmp_path / "model"
    model.write_bytes(b"weights")
    root = tmp_path / "run"
    args = ["run", "--formula", "Si", "--target-successes", "2", "--run-dir", str(root), "--output-dir", str(tmp_path / "structures"),
            "--seed-cell", str(seed), "--model", str(model), "--ap-executable", str(fake_ap[0])]
    assert cli.main(args) == 0
    assert cli.main(["resume", str(root)]) == 0
    assert len(fake_ap[1].read_text().splitlines()) == 2
    assert read_run(root)["spec"]["target_successes"] == 2


def test_run_defaults_and_dry_run_do_not_compute(tmp_path, fake_ap):
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    root = tmp_path / "run"
    assert cli.main(["run", "--formula", "Si", "--run-dir", str(root), "--output-dir", str(tmp_path / "structures"), "--seed-cell", str(seed),
                     "--backend", "ase", "--calculator", "ase:fake", "--ap-executable", str(fake_ap[0]),
                     "--dry-run"]) == 0
    assert read_run(root)["spec"]["target_successes"] == 500
    assert not fake_ap[1].exists()


@pytest.mark.parametrize("extra", [["--omp-threads", "0"], ["--chunk-size", "0"], ["--max-attempts", "-1"],
                                  ["--workers", "0"], ["--partition", "compute"]])
def test_invalid_cli_settings_do_not_create_runs(tmp_path, fake_ap, extra):
    root = tmp_path / "absent"
    assert cli.main(["run", "--formula", "Si", "--run-dir", str(root), "--output-dir", str(tmp_path / "structures"), *extra]) == 1
    assert not root.exists()


def test_status_reports_target_progress_json(make_run, capsys):
    root = make_run(target=1)
    assert cli.main(["status", str(root), "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["tasks"][0]["status"] == "PENDING"


def test_invalid_slurm_cpu_request_does_not_publish_a_run(tmp_path):
    root = tmp_path / "absent"
    assert cli.main(["run", "--formula", "Si", "--executor", "slurm", "--cpus-per-task", "0",
                     "--run-dir", str(root), "--output-dir", str(tmp_path / "structures")]) == 1
    assert not root.exists()
