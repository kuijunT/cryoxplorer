"""Prepare an opt-in, private AP copy that persists torch-sim's own per-system verdict."""

import argparse
import hashlib
import shutil
import sys
from importlib import metadata, util
from pathlib import Path

# Only the reviewed local AIRSSpy fork and optimizer have this serialization gap.
RUNNERS = {
    "airsspy/jf/ml_runners.py": "51adbdbbdc5f702081974e54dec4af63789116bf6dae4dbee23952483d4f8fdf",
    "torch_sim/runners.py": "fe1a364518ccbc3c5dc37ec8f026ac52ebc2d00966be546eb2581bffe0d9bb88",
}
CHECK = """        # CryoXplorer 2026-12-16: preserve the optimizer's per-system verdict.
        # Reaching max_steps also returns a state, including for unfinished systems.
        final_flags = None
        if convergence_mode in {"force", "force_stress"}:
            final_flags = conv_fn(converged_state).detach().cpu().tolist()
            if (
                len(final_atoms_list) != len(struct_names)
                or len(final_flags) != len(struct_names)
                or any(type(value) is not bool for value in final_flags)
            ):
                raise ValueError("Expected one Boolean convergence flag per input")
"""
SAVE = """            if final_flags is not None:
                atoms.info["relax_converged"] = final_flags[index]
"""


def _reviewed_file(relative: str) -> Path:
    """Verify the actual import location, including any developer checkout on sys.path."""
    package, child = relative.split("/", 1)
    spec = util.find_spec(package)
    if spec is None or not spec.origin:
        raise FileNotFoundError(f"Missing {package} in the active environment")
    path = Path(spec.origin).parent / child
    if hashlib.sha256(path.read_bytes()).hexdigest() != RUNNERS[relative]:
        raise ValueError(f"Unrecognized {relative}. Use a compatible AP build or review it separately.")
    return path


def _annotate(text: str) -> str:
    """Record the same force or force/stress criterion on the final, restored batch."""
    start = text.index("        final_atoms_list = ts.io.state_to_atoms(converged_state)\n")
    check = text.index("        outputs = ", start)
    save = text.index('            atoms.info["extern_pressure"]', check)
    return text[:check] + CHECK + text[check:save] + SAVE + text[save:]


def prepare(destination: Path) -> Path:
    """Build a new private launcher directory. Never overwrite a package or existing target."""
    if sys.platform != "linux" or any(c.isspace() for c in sys.executable) or len(sys.executable.encode()) > 245:
        raise ValueError("Use a Linux Python executable with a short path without whitespace")
    if metadata.version("airsspy") != "0.1.4" or metadata.version("torch-sim-atomistic") != "0.6.1":
        raise ValueError("This helper is only for the reviewed AIRSSpy 0.1.4 and torch-sim-atomistic 0.6.1")
    runner = _reviewed_file("airsspy/jf/ml_runners.py")
    _reviewed_file("torch_sim/runners.py")
    original = runner.parents[1]
    if destination.resolve().is_relative_to(original.resolve()) or any(p.is_symlink() for p in original.rglob("*")):
        raise ValueError("Use a separate destination and a package without symlinks")
    source = _annotate(runner.read_text(encoding="utf-8"))
    compile(source, str(runner), "exec")
    destination.mkdir(mode=0o700)
    private = destination / "airsspy"
    shutil.copytree(original, private, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (private / "jf/ml_runners.py").write_text(source, encoding="utf-8")
    launcher = destination / "ap"
    digest = hashlib.sha256(source.encode()).hexdigest()
    launcher.write_text(
        f"#!{sys.executable}\n"
        f"# Private AIRSSpy runner SHA256 {digest}\n"
        "import hashlib, sys\n"
        "from pathlib import Path\n"
        "root = Path(__file__).resolve().parent\n"
        "source = (root / 'airsspy/jf/ml_runners.py').read_bytes()\n"
        f"if hashlib.sha256(source).hexdigest() != '{digest}':\n"
        "    raise RuntimeError('Private AP runner changed')\n"
        "sys.path.insert(0, str(root))\n"
        "from airsspy.cli import cli\n"
        "sys.exit(cli())\n",
        encoding="utf-8",
    )
    launcher.chmod(0o700)
    return launcher


def main() -> None:
    """Print the optional AP executable to use for new trial runs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New private directory with an existing parent")
    args = parser.parse_args()
    print(prepare(args.destination.absolute()))


if __name__ == "__main__":
    main()
