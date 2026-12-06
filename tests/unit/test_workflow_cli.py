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
    args = [
        "run",
        "--formula",
        "Si",
        "--num-structures",
        "2",
        "--run-dir",
        str(root),
        "--output-dir",
        str(tmp_path / "structures"),
        "--seed-cell",
        str(seed),
        "--backend",
        "symmetrix",
        "--model",
        str(model),
        "--ap-executable",
        str(fake_ap[0]),
    ]
    assert cli.main(args) == 0
    assert cli.main(["resume", str(root)]) == 0
    assert len(fake_ap[1].read_text().splitlines()) == 2
    assert "target_successes" not in read_run(root)["spec"]
    assert read_run(root)["spec"]["num_structures"] == 2


def test_run_defaults_and_dry_run_do_not_compute(tmp_path, fake_ap):
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    root = tmp_path / "run"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--run-dir",
                str(root),
                "--output-dir",
                str(tmp_path / "structures"),
                "--seed-cell",
                str(seed),
                "--backend",
                "ase",
                "--calculator",
                "ase:fake",
                "--ap-executable",
                str(fake_ap[0]),
                "--dry-run",
            ]
        )
        == 0
    )
    assert "target_successes" not in read_run(root)["spec"]
    assert read_run(root)["spec"]["num_structures"] == 1
    assert not fake_ap[1].exists()


@pytest.mark.parametrize(
    "extra",
    [
        ["--omp-threads", "0"],
        ["--chunk-size", "0"],
        ["--workers", "0"],
        ["--partition", "compute"],
        ["--num-structures", "0"],
        ["--num-structures", "-1"],
    ],
)
def test_invalid_cli_settings_do_not_create_runs(tmp_path, fake_ap, extra):
    root = tmp_path / "absent"
    assert (
        cli.main(
            ["run", "--formula", "Si", "--run-dir", str(root), "--output-dir", str(tmp_path / "structures"), *extra]
        )
        == 1
    )
    assert not root.exists()


def test_status_reports_target_progress_json(make_run, capsys):
    root = make_run(target=1)
    assert cli.main(["status", str(root), "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["tasks"][0]["status"] == "PENDING"


def test_invalid_slurm_cpu_request_does_not_publish_a_run(tmp_path):
    root = tmp_path / "absent"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--executor",
                "slurm",
                "--cpus-per-task",
                "0",
                "--run-dir",
                str(root),
                "--output-dir",
                str(tmp_path / "structures"),
            ]
        )
        == 1
    )
    assert not root.exists()


def test_num_structures_preserves_total_chunking_and_resume(tmp_path, fake_ap):
    from cryoxplorer.records import candidate_records

    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    root = tmp_path / "run"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--generator",
                "airss",
                "--generate-only",
                "--num-structures",
                "5",
                "--chunk-size",
                "2",
                "--seed-cell",
                str(seed),
                "--ap-executable",
                str(fake_ap[0]),
                "--run-dir",
                str(root),
                "--output-dir",
                str(tmp_path / "structures"),
                "--no-progress",
            ]
        )
        == 0
    )
    spec = read_run(root)["spec"]
    assert spec["num_structures"] == 5 and "target_successes" not in spec and spec["chunk_size"] == 2
    assert [row["status"] for row in candidate_records(root / "Si")] == ["GENERATED"] * 5
    calls = fake_ap[1].read_bytes()
    assert [len(json.loads(line)["attempts"]) for line in calls.splitlines()] == [2, 2, 1]
    assert cli.main(["resume", str(root), "--no-progress"]) == 0
    assert fake_ap[1].read_bytes() == calls


def test_num_structures_help_and_argument_validation(capsys):
    with pytest.raises(SystemExit) as help_exit:
        cli._workflow_args("run", ["--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    assert "--num-structures" in help_text and "--chunk-size" in help_text
    assert "--stop-after-attempts" not in help_text
    assert "--target-successes" not in help_text and "--max-attempts" not in help_text
    assert cli._workflow_args("run", ["--formula", "Si"]).num_structures is None
    for extra in (["--stop-after-attempts", "1"], ["--target-successes", "1"], ["--max-attempts", "1"]):
        with pytest.raises(SystemExit) as invalid_exit:
            cli._workflow_args("run", ["--formula", "Si", *extra])
        assert invalid_exit.value.code == 2


@pytest.mark.parametrize("generate_only", [False, True])
def test_default_count_one_does_not_retry_for_convergence(tmp_path, fake_ap, monkeypatch, generate_only):
    from cryoxplorer.records import candidate_records
    from cryoxplorer.workflow import RunOptions

    assert RunOptions().num_structures is None
    monkeypatch.setenv("FAKE_MODE", "never")
    seed = tmp_path / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    root = tmp_path / "run"
    args = [
        "run",
        "--formula",
        "Si",
        "--seed-cell",
        str(seed),
        "--run-dir",
        str(root),
        "--output-dir",
        str(tmp_path / "structures"),
        "--ap-executable",
        str(fake_ap[0]),
        "--no-progress",
    ]
    assert (
        cli.main([*args, *(["--generate-only"] if generate_only else ["--backend", "ase", "--calculator", "ase:fake"])])
        == 0
    )
    rows = candidate_records(root / "Si")
    assert len(rows) == 1
    assert rows[0]["status"] == ("GENERATED" if generate_only else "NONCONVERGED")
    before = fake_ap[1].read_bytes()
    assert cli.main(["resume", str(root), "--no-progress"]) == 0
    assert fake_ap[1].read_bytes() == before


def test_replay_default_consumes_finite_library(make_run, tmp_path, fake_ap):
    from cryoxplorer.records import candidate_records
    from cryoxplorer.workflow import run_formula

    generated = make_run(target=None, max_attempts=2, generate_only=True)
    assert run_formula(generated, "Si")["generated"] == 2
    root = tmp_path / "replay-default"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--input-candidates",
                str(generated),
                "--run-dir",
                str(root),
                "--output-dir",
                str(tmp_path / "replayed"),
                "--backend",
                "ase",
                "--calculator",
                "ase:fake",
                "--ap-executable",
                str(fake_ap[0]),
                "--no-progress",
            ]
        )
        == 0
    )
    assert len(read_run(root)["spec"]["libraries"]["Si"]) == 2
    assert len(candidate_records(root / "Si")) == 2


def test_airss_yaml_seed_and_explicit_override_are_frozen(tmp_path, fake_ap):
    import yaml

    seed = tmp_path / "custom.cell"
    seed.write_text("#VARVOL=30\n")
    config = tmp_path / "airss.yaml"
    config.write_text(yaml.safe_dump({"seed_cell": "custom.cell"}))
    root = tmp_path / "yaml-run"
    common = [
        "run",
        "--formula",
        "Si",
        "--generate-only",
        "--ap-executable",
        str(fake_ap[0]),
        "--generator-config",
        str(config),
        "--max_running_time",
        "20",
        "--no-progress",
    ]
    assert cli.main([*common, "--run-dir", str(root), "--output-dir", str(tmp_path / "yaml-output")]) == 0
    assert (root / "inputs/seed.cell").read_bytes() == seed.read_bytes()
    assert read_run(root)["spec"]["max_running_time"] == 20
    assert read_run(root)["spec"]["num_structures"] == 1
    override = tmp_path / "override.cell"
    override.write_text("#VARVOL=40\n")
    config.write_text("seed_cell: missing.cell\n")
    other = tmp_path / "override-run"
    assert (
        cli.main(
            [
                *common,
                "--seed-cell",
                str(override),
                "--run-dir",
                str(other),
                "--output-dir",
                str(tmp_path / "override-output"),
            ]
        )
        == 0
    )
    assert (other / "inputs/seed.cell").read_bytes() == override.read_bytes()


def test_pure_airss_skips_relaxation_model_and_cache(tmp_path, fake_ap, monkeypatch):
    from cryoxplorer import ap
    from cryoxplorer.relaxation.config import RelaxationConfig

    def forbidden(*args):
        raise AssertionError("Pure generation must not resolve a relaxation model/cache")

    monkeypatch.setattr(RelaxationConfig, "local_model_path", forbidden)
    monkeypatch.setattr(ap, "prepare_symmetrix_cache", forbidden)
    root = tmp_path / "run"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--generate-only",
                "--run-dir",
                str(root),
                "--output-dir",
                str(tmp_path / "output"),
                "--ap-executable",
                str(fake_ap[0]),
                "--no-progress",
            ]
        )
        == 0
    )
    assert read_run(root)["spec"]["model_hashes"] == {}
    with pytest.raises(SystemExit):
        cli._workflow_args("run", ["--formula", "Si", "--time-budget-seconds", "1"])


@pytest.mark.parametrize("chunk", [1, 2])
def test_airss_failed_generation_consumes_requested_attempts(tmp_path, fake_ap, monkeypatch, chunk):
    from cryoxplorer.records import cached_progress, candidate_records

    monkeypatch.setenv("FAKE_MODE", "slow_generation")
    root = tmp_path / "run"
    assert (
        cli.main(
            [
                "run",
                "--formula",
                "Si",
                "--generate-only",
                "--num-structures",
                "3",
                "--chunk-size",
                str(chunk),
                "--candidate-timeout",
                "0.1",
                "--ap-executable",
                str(fake_ap[0]),
                "--run-dir",
                str(root),
                "--output-dir",
                str(tmp_path / "output"),
                "--no-progress",
            ]
        )
        == 0
    )
    rows = candidate_records(root / "Si")
    assert len(rows) == 3 and all(row["status"] == "GENERATION_FAILED" for row in rows)
    assert cached_progress(root / "Si")["reason"] == "count_reached"
