"""Check the optional AP serialization fix without requiring any scientific backend."""

import hashlib
from importlib.util import module_from_spec, spec_from_file_location
from types import SimpleNamespace

import pytest
from scripts import prepare_torchsim_ap as helper

FIXTURE = """class Runner:
    def export(self, ts, struct_names, converged_state, conv_fn, convergence_mode):
        final_atoms_list = ts.io.state_to_atoms(converged_state)
        outputs = {}
        for index, (name, atoms) in enumerate(zip(struct_names, final_atoms_list)):
            atoms.info["extern_pressure"] = 0.0
            outputs[name] = atoms.info
        return outputs
"""


@pytest.fixture
def packages(tmp_path, monkeypatch):
    paths = {}
    for relative in helper.RUNNERS:
        file = tmp_path / relative
        file.parent.mkdir(parents=True)
        file.write_text(FIXTURE if "airsspy" in relative else "reviewed")
        paths[relative.split("/")[0]] = tmp_path / relative.split("/")[0] / "__init__.py"
        monkeypatch.setitem(helper.RUNNERS, relative, hashlib.sha256(file.read_bytes()).hexdigest())
    versions = {"airsspy": "0.1.4", "torch-sim-atomistic": "0.6.1"}
    monkeypatch.setattr(helper, "metadata", SimpleNamespace(version=versions.get))
    monkeypatch.setattr(helper, "util", SimpleNamespace(find_spec=lambda name: SimpleNamespace(origin=paths[name])))
    return tmp_path / "airsspy/jf/ml_runners.py"


def test_private_copy_preserves_mixed_verdicts_and_leaves_original_untouched(tmp_path, packages):
    folder = tmp_path / "private"
    executable = helper.prepare(folder)
    assert executable.stat().st_mode & 0o777 == 0o700
    assert packages.read_text() == FIXTURE
    spec = spec_from_file_location("test_runner", folder / "airsspy/jf/ml_runners.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    runner = module.Runner()
    ts = SimpleNamespace(io=SimpleNamespace(state_to_atoms=lambda state: [SimpleNamespace(info={}) for _ in state]))

    def check(flags):
        return SimpleNamespace(detach=lambda: SimpleNamespace(cpu=lambda: SimpleNamespace(tolist=lambda: flags)))

    for mode in ("force", "force_stress"):
        output = runner.export(ts, ["a", "b"], [False, True], check, mode)
        assert output["a"]["relax_converged"] is False
        assert output["b"]["relax_converged"] is True
        for invalid in ([1, 0], [True]):
            with pytest.raises(ValueError, match="one Boolean"):
                runner.export(ts, ["a", "b"], invalid, check, mode)
    assert "relax_converged" not in runner.export(ts, ["a"], [False], None, "energy")["a"]
    with pytest.raises(FileExistsError):
        helper.prepare(folder)


def test_unknown_upstream_never_creates_a_copy(tmp_path, packages):
    packages.write_text("# changed")
    destination = tmp_path / "new"
    with pytest.raises(ValueError, match="Unrecognized"):
        helper.prepare(destination)
    assert not destination.exists()
