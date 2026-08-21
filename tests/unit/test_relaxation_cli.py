from types import SimpleNamespace

import airss_benchmark.relaxation.cli as cli_module


def test_cli_uses_torch_sim_preset_without_calculator(monkeypatch) -> None:
    captured = {}

    def fake_relax_formulas(formulas, structures_root, config, max_workers, ap_executable):
        captured["formulas"] = formulas
        captured["config"] = config
        return [SimpleNamespace(success=True)]

    monkeypatch.setattr(cli_module, "relax_formulas", fake_relax_formulas)

    returncode = cli_module.main(["--formula", "Si"])

    assert returncode == 0
    assert captured["formulas"] == ["Si"]
    assert captured["config"].backend == "torch_sim"
    assert captured["config"].calculator == "torch-sim:mace:medium-mpa-0"
    assert captured["config"].device == "cpu"
    assert captured["config"].batch_size == 8


def test_cli_explicit_options_override_backend_preset(monkeypatch) -> None:
    captured = {}

    def fake_relax_formulas(formulas, structures_root, config, max_workers, ap_executable):
        captured["config"] = config
        return [SimpleNamespace(success=True)]

    monkeypatch.setattr(cli_module, "relax_formulas", fake_relax_formulas)

    returncode = cli_module.main(
        [
            "--formula", "Si", "--backend", "torch_sim", "--calculator", "torch-sim:mace:custom",
            "--fmax", "0.02", "--batch-size", "4", "--no-pack"
        ]
    )

    assert returncode == 0
    assert captured["config"].calculator == "torch-sim:mace:custom"
    assert captured["config"].fmax == 0.02
    assert captured["config"].batch_size == 4
    assert not captured["config"].pack
