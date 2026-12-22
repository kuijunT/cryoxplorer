"""Exercise launcher arguments in a disposable relocated tree, without running scientific jobs."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest


def relocated_script(tmp_path, name):
    project = tmp_path / "relocated-project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    source = Path(__file__).resolve().parents[2] / "scripts" / name
    binary = tmp_path / "bin"
    binary.mkdir()
    executable = binary / "matcsg"
    executable.write_text(
        f'#!{sys.executable}\nimport json, os, sys\nprint(json.dumps({{"cwd": os.getcwd(), "argv": sys.argv[1:]}}))\n'
    )
    executable.chmod(0o755)
    activation = tmp_path / "activate"
    activation.write_text(f'export PATH={shlex.quote(str(binary))}:"$PATH"\n')
    text = re.sub(
        r"^ACTIVATE_SCRIPT=.*$",
        "ACTIVATE_SCRIPT=" + shlex.quote(str(activation)),
        source.read_text(),
        flags=re.MULTILINE,
    )
    script = scripts / name
    script.write_text(text)
    return project, script


@pytest.mark.parametrize("name", ["run_local.sh", "relax_L5_1000_local.sh", "relax_L8_1000_local.sh"])
def test_launchers_use_their_own_project_and_new_output(tmp_path, name):
    project, script = relocated_script(tmp_path, name)
    result = subprocess.run(["bash", str(script), "--dry-run"], cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert Path(payload["cwd"]) == project
    args = payload["argv"]
    assert args[0] == "run" and args[-1] == "--dry-run"
    output = Path(args[args.index("--output-dir") + 1])
    control = Path(args[args.index("--run-dir") + 1])
    assert output.is_relative_to(project) and control.is_relative_to(project)
    if name.startswith("relax_"):
        inputs = Path(args[args.index("--input-candidates") + 1])
        assert not inputs.is_relative_to(project)
        assert inputs != output


@pytest.mark.parametrize("level", ["L5", "L8"])
def test_replay_launcher_resumes_only_the_new_control_directory(tmp_path, level):
    project, script = relocated_script(tmp_path, f"relax_{level}_1000_local.sh")
    control = project / "runs" / f"relax-{level}"
    control.mkdir(parents=True)
    (control / "run.json").write_text("{}")
    result = subprocess.run(["bash", str(script)], cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    args = json.loads(result.stdout)["argv"]
    assert args[:2] == ["resume", str(control)]
