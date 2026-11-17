from pathlib import Path

import pytest

from cryoxplorer import cli
from cryoxplorer.records import read_run


def arguments(fake_ap):
    return ["run", "--ap-executable", str(fake_ap[0]), "--dry-run"]


@pytest.mark.parametrize("extra", [[], ["--formula", "C"]])
@pytest.mark.parametrize("output,control", [(False, False), (True, False), (False, True), (True, True)])
def test_formula_defaults_and_explicit_paths(tmp_path, monkeypatch, fake_ap, extra, output, control):
    monkeypatch.chdir(tmp_path)
    args = [*arguments(fake_ap), "--formula", "Si", *extra]
    if output:
        args += ["--output-dir", "explicit-output"]
    if control:
        args += ["--run-dir", "explicit-run"]
    assert cli.main(args) == 0
    root = tmp_path / "explicit-run" if control else next((tmp_path / "runs").iterdir())
    record = read_run(root)
    assert record["spec"]["mode"] == "generate"
    assert root == (tmp_path / "explicit-run" if control else tmp_path / "runs" / record["run_id"])
    assert Path(record["spec"]["output_dir"]) == (
        tmp_path / "explicit-output" if output else tmp_path / "outputs" / record["run_id"])
    assert len(record["spec"]["formulas"]) == (2 if extra else 1)


@pytest.mark.parametrize("extra", [["--model", "missing"], ["--fmax", "0.1"], ["--device", "cpu"],
                                  ["--optimizer", "FIRE"], ["--max-iterations", "200"],
                                  ["--pressure", "0.001"], ["--batch-size", "1"], ["--keep-trajectories"],
                                  ["--calculator", "ase:fake"], ["--input-candidates", "library"],
                                  ["--generate-only", "--backend", "ase"]])
def test_mode_conflicts_leave_no_run(tmp_path, monkeypatch, fake_ap, extra):
    monkeypatch.chdir(tmp_path)
    assert cli.main([*arguments(fake_ap), "--formula", "Si", *extra]) == 1
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize("containers", [False, True])
def test_csv_independent_runs(tmp_path, monkeypatch, fake_ap, containers):
    monkeypatch.chdir(tmp_path)
    files = []
    for name in ("a", "b"):
        directory = tmp_path / name
        directory.mkdir()
        csv = directory / "same.csv"
        csv.write_text("formula\nSi\nSi\n")
        files.append(csv)
    args = [*arguments(fake_ap), "--csv", str(files[0]), "--csv", str(files[1])]
    if containers:
        args += ["--output-dir", "out", "--run-dir", "control"]
    assert cli.main(args) == 0
    ids = []
    for csv in files:
        candidates = (tmp_path / "control" if containers else csv.parent / "runs").glob("*/run.json")
        records = [(path.parent, read_run(path.parent)) for path in candidates]
        root, record = next((root, rec) for root, rec in records if rec["spec"]["sources"][0]["path"] == str(csv))
        ids.append(record["run_id"])
        assert record["spec"]["formulas"] == ["Si"]
        assert root.name == record["run_id"]
        assert Path(record["spec"]["output_dir"]) == (
            (tmp_path / "out" if containers else csv.parent / "outputs") / record["run_id"])
    assert len(set(ids)) == 2


@pytest.mark.parametrize("bad", ["duplicate", "invalid", "conflict"])
def test_all_csv_preflight_before_creation(tmp_path, monkeypatch, fake_ap, bad):
    monkeypatch.chdir(tmp_path)
    first = tmp_path / "first.csv"
    first.write_text("formula\nSi\n")
    second = tmp_path / "second.csv"
    second.write_text("bad\nC\n" if bad == "invalid" else "formula\nC\n")
    if bad == "duplicate":
        second.unlink()
        second.symlink_to(first)
    extra = []
    if bad == "conflict":
        (tmp_path / "blocked").write_text("keep")
        extra = ["--run-dir", "blocked"]
    assert cli.main([*arguments(fake_ap), "--csv", str(first), "--csv", str(second), *extra]) == 1
    assert not (tmp_path / "runs").exists()
    assert not (tmp_path / "outputs").exists()


def test_seed_anchor_and_csv_priority(tmp_path, monkeypatch, fake_ap):
    monkeypatch.chdir(tmp_path)
    directory = tmp_path / "seeds"
    directory.mkdir()
    seed = directory / "seed.cell"
    seed.write_text("#VARVOL=20\n")
    assert cli.main([*arguments(fake_ap), "--formula", "Si", "--seed-cell", "seeds/seed.cell"]) == 0
    root = next((directory / "runs").iterdir())
    assert Path(read_run(root)["spec"]["output_dir"]).parent == directory / "outputs"
    csv = tmp_path / "data.csv"
    csv.write_text("formula\nSi\n")
    assert cli.main([*arguments(fake_ap), "--csv", str(csv), "--seed-cell", str(seed)]) == 0
    assert len(list((tmp_path / "runs").iterdir())) == 1


def test_resume_keeps_mode_and_paths(tmp_path, monkeypatch, fake_ap):
    monkeypatch.chdir(tmp_path)
    assert cli.main([*arguments(fake_ap), "--formula", "Si"]) == 0
    root = next((tmp_path / "runs").iterdir())
    before = (root / "run.json").read_bytes()
    monkeypatch.chdir(tmp_path.parent)
    assert cli.main(["resume", str(root), "--dry-run"]) == 0
    assert (root / "run.json").read_bytes() == before


def test_csv_local_execution_order(tmp_path, monkeypatch, fake_ap):
    from cryoxplorer import execution

    monkeypatch.chdir(tmp_path)
    csvs = [tmp_path / name for name in ("one.csv", "two.csv")]
    for csv in csvs:
        csv.write_text("formula\nSi\n")
    seen = []
    def execute(root, workers, **kwargs):
        seen.append(read_run(root)["spec"]["sources"][0]["path"])
        return len(seen) != 1
    monkeypatch.setattr(execution, "execute_local", execute)
    assert cli.main(["run", "--csv", str(csvs[0]), "--csv", str(csvs[1]),
                     "--ap-executable", str(fake_ap[0])]) == 1
    assert seen == list(map(str, csvs))


def test_slurm_submits_each_csv_independently(tmp_path, monkeypatch, fake_ap, capsys):
    from cryoxplorer.slurm import execution

    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(execution, "submit", lambda root, workers, options, **kwargs:
                        seen.append((read_run(root), workers, kwargs["dry_run"])))
    csvs = [tmp_path / name for name in ("one.csv", "two.csv")]
    for csv in csvs:
        csv.write_text("formula\nSi\n")
    assert cli.main([*arguments(fake_ap), "--csv", str(csvs[0]), "--csv", str(csvs[1]),
                     "--executor", "slurm", "--workers", "3"]) == 0
    assert len(seen) == 2 and all(workers == 3 and dry for _, workers, dry in seen)
    assert [record["spec"]["sources"][0]["path"] for record, _, _ in seen] == list(map(str, csvs))
    assert "total concurrency may add up" in capsys.readouterr().out


@pytest.mark.parametrize("output,control", [(False, False), (True, False), (False, True), (True, True)])
def test_single_csv_real_parent_and_explicit_paths(tmp_path, monkeypatch, fake_ap, output, control):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    csv = data / "actual.csv"
    csv.write_text("formula\nSi\n")
    link = tmp_path / "link.csv"
    link.symlink_to(csv)
    args = [*arguments(fake_ap), "--csv", "link.csv"]
    if output:
        args += ["--output-dir", "out"]
    if control:
        args += ["--run-dir", "run"]
    assert cli.main(args) == 0
    root = tmp_path / "run" if control else next((data / "runs").iterdir())
    record = read_run(root)
    assert root == (tmp_path / "run" if control else data / "runs" / record["run_id"])
    assert Path(record["spec"]["output_dir"]) == (
        tmp_path / "out" if output else data / "outputs" / record["run_id"])


def test_yaml_only_seed_does_not_anchor(tmp_path, monkeypatch, fake_ap):
    monkeypatch.chdir(tmp_path)
    directory = tmp_path / "settings"
    directory.mkdir()
    (directory / "seed.cell").write_text("#VARVOL=20\n")
    (directory / "airss.yaml").write_text("seed_cell: seed.cell\n")
    assert cli.main([*arguments(fake_ap), "--formula", "Si", "--generator-config", "settings/airss.yaml"]) == 0
    assert len(list((tmp_path / "runs").iterdir())) == 1
    assert not (directory / "runs").exists()


def test_existing_control_and_symlink_output_remain_unchanged(tmp_path, monkeypatch, fake_ap):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "existing"
    root.mkdir()
    sentinel = root / "run.json"
    sentinel.write_bytes(b"historical bytes")
    assert cli.main([*arguments(fake_ap), "--formula", "Si", "--run-dir", str(root)]) == 1
    assert sentinel.read_bytes() == b"historical bytes"
    (tmp_path / "link").symlink_to(root, target_is_directory=True)
    assert cli.main([*arguments(fake_ap), "--formula", "Si", "--output-dir", "link/new"]) == 1
    assert not (root / "new").exists()
