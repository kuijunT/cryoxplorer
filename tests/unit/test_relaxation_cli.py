from types import SimpleNamespace

import airss_benchmark.relaxation.cli as cli_module


def test_cli_uses_torch_sim_preset_without_calculator(monkeypatch) -> None:
    captured = {}

    def fake_relax_formulas(formulas, structures_root, config, max_workers, ap_executable, retry_incomplete=False):
        captured["formulas"] = formulas
        captured["config"] = config
        captured["retry_incomplete"] = retry_incomplete
        return [SimpleNamespace(success=True)]

    monkeypatch.setattr(cli_module, "relax_formulas", fake_relax_formulas)

    returncode = cli_module.main(["--formula", "Si"])

    assert returncode == 0
    assert captured["formulas"] == ["Si"]
    assert captured["config"].backend == "torch_sim"
    assert captured["config"].calculator.endswith("/data/model/2023-12-03-mace-128-L1_epoch-199.model")
    assert captured["config"].device == "cpu"
    assert captured["config"].batch_size == 4
    assert not captured["config"].keep
    assert not captured["retry_incomplete"]


def test_cli_explicit_options_override_backend_preset(monkeypatch) -> None:
    captured = {}

    def fake_relax_formulas(formulas, structures_root, config, max_workers, ap_executable, retry_incomplete=False):
        captured["config"] = config
        captured["retry_incomplete"] = retry_incomplete
        return [SimpleNamespace(success=True)]

    monkeypatch.setattr(cli_module, "relax_formulas", fake_relax_formulas)

    returncode = cli_module.main(
        [
            "--formula", "Si", "--backend", "torch_sim", "--calculator", "torch-sim:mace:custom",
            "--fmax", "0.02", "--batch-size", "4", "--shard-size", "25", "--no-pack"
        ]
    )

    assert returncode == 0
    assert captured["config"].calculator == "torch-sim:mace:custom"
    assert captured["config"].fmax == 0.02
    assert captured["config"].batch_size == 4
    assert captured["config"].shard_size == 25
    assert not captured["config"].pack


def test_cli_forwards_explicit_retry_incomplete(monkeypatch) -> None:
    captured = {}

    def fake_relax_formulas(formulas, structures_root, config, max_workers, ap_executable, retry_incomplete=False):
        captured["retry_incomplete"] = retry_incomplete
        return [SimpleNamespace(success=True)]

    monkeypatch.setattr(cli_module, "relax_formulas", fake_relax_formulas)

    assert cli_module.main(["--formula", "Si", "--retry-incomplete"]) == 0
    assert captured["retry_incomplete"]


def test_cli_keep_preserves_all_per_structure_artifacts(monkeypatch) -> None:
    captured = {}

    def fake_relax_formulas(formulas, structures_root, config, max_workers, ap_executable, retry_incomplete=False):
        captured["config"] = config
        return [SimpleNamespace(success=True)]

    monkeypatch.setattr(cli_module, "relax_formulas", fake_relax_formulas)

    assert cli_module.main(["--formula", "Si", "--keep"]) == 0
    assert captured["config"].keep
