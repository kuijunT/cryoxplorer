"""Site-controlled Linux resources and private workbench directories."""

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from cryoxplorer import __version__
from cryoxplorer.generation.registry import GENERATORS
from cryoxplorer.paths import contains_symlink
from cryoxplorer.relaxation.config import DEFAULT_MODEL_PATH, PRESETS
from cryoxplorer.store import component


def identifier(value: str) -> str:
    """Accept only the 128-bit identifiers issued by the client."""
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{32}", value):
        raise ValueError("Invalid experiment or request ID")
    return value


def confined(path: Path, roots: tuple[Path, ...]) -> Path:
    """Refuse symlinks and paths outside explicitly trusted directory trees."""
    if not path.is_absolute() or ".." in path.parts or contains_symlink(path):
        raise ValueError("Expected an absolute path without traversal or symbolic links")
    if not any(path.is_relative_to(root) for root in roots):
        raise ValueError("Directory outside the configured workspace and history roots")
    return path


def check_files(*paths: Path) -> None:
    """Reject symlinks, pipes and devices before reading state or opening an advisory lock."""
    for path in paths:
        if contains_symlink(path) or (path.exists() and not path.is_file()):
            raise ValueError(f"Expected a regular file without symbolic links: {path.name}")


def _package(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _cuda_runtime_visible() -> bool:
    """Check the exact library name used by Symmetrix without loading CUDA into the Agent."""
    try:
        probe = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", "from ctypes import CDLL\nCDLL('libcudart.so')"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def _lingering():
    loginctl = shutil.which("loginctl")
    if not loginctl or not shutil.which("systemd-run"):
        return False
    try:
        probe = subprocess.run(
            [loginctl, "show-user", str(os.getuid()), "-p", "Linger", "--value"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0 and probe.stdout.strip() == "yes"


@dataclass(frozen=True)
class Resources:
    """Read-only policy loaded from the computing user's own configuration, never the browser."""

    workspace: Path
    history: tuple[Path, ...] = ()
    models: dict[str, Path] = field(default_factory=dict)
    profiles: dict[str, dict] = field(default_factory=dict)
    references: dict[str, Path] = field(default_factory=dict)
    slurm_only: bool = False
    systemd: bool = False
    model_backends: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, filename: Path | None = None):
        """Load optional local registrations without creating any project directory."""
        default = Path.home() / ".config/cryoxplorer/agent.json"
        path = filename or Path(os.environ.get("CRYOX_AGENT_CONFIG", default))
        if path.exists() or path.is_symlink() or filename or "CRYOX_AGENT_CONFIG" in os.environ:
            check_files(path)
            if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o022:
                raise PermissionError("Agent configuration must be owned by you and not writable by others")
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            data = {}
        if not isinstance(data, dict) or set(data) - {
            "workspace",
            "history",
            "models",
            "profiles",
            "references",
            "slurm_only",
            "supervisor",
        }:
            raise ValueError("Invalid agent configuration")
        workspace = Path(data.get("workspace", "~/CryoXplorerProjects")).expanduser()
        history = tuple(Path(item).expanduser() for item in data.get("history", []))
        for directory in (workspace, *history):
            confined(directory, (directory,))
            if directory == Path("/") or (directory.exists() and not directory.is_dir()):
                raise ValueError(f"Invalid project directory: {directory}")
        if workspace.exists() and (workspace.stat().st_uid != os.getuid() or workspace.stat().st_mode & 0o022):
            raise PermissionError("Use a private project directory owned by your Linux user")
        default_models = {"MACE": DEFAULT_MODEL_PATH} if DEFAULT_MODEL_PATH.is_file() else {}
        models = {component(k): Path(v).expanduser() for k, v in data.get("models", default_models).items()}
        references = {component(k): Path(v).expanduser() for k, v in data.get("references", {}).items()}
        profiles = data.get("profiles", {})
        for key, profile in profiles.items():
            component(key)
            if profile["generator"] not in GENERATORS or profile.get("kind", "formula") not in {"formula", "task"}:
                raise ValueError(f"Invalid profile: {key}")
            profile["path"] = Path(profile["path"]).expanduser()
        for resource in (*models.values(), *references.values(), *(item["path"] for item in profiles.values())):
            if not resource.is_absolute() or ".." in resource.parts:
                raise ValueError(f"Use a real absolute path for registered resources: {resource}")
            check_files(resource)
        supervisor = data.get("supervisor", "auto")
        if supervisor not in {"auto", "systemd", "session"} or type(data.get("slurm_only", False)) is not bool:
            raise ValueError("Invalid supervisor or slurm_only setting")
        return cls(
            workspace,
            history,
            models,
            profiles,
            references,
            data.get("slurm_only", False),
            supervisor == "systemd" or (supervisor == "auto" and _lingering()),
        )

    def registration(self, experiment: str) -> Path:
        """Locate a managed pointer or a legacy registration in the default workspace."""
        return confined(self.workspace / ".cryoxplorer" / identifier(experiment), (self.workspace,))

    def control(self, experiment: str) -> Path:
        """Resolve the actual management directory, including experiments on other drives."""
        from cryoxplorer.agent.storage import resolve_control

        return resolve_control(self, identifier(experiment))

    def check_path(self, path: Path) -> Path:
        return confined(path, (self.workspace, *self.history))

    def capabilities(self, *, runtime_probe=True):
        """Advertise selectable profiles, scientific defaults and login-host checks."""
        from cryoxplorer.config.generators import DEFAULT_CONFIG_DIR
        from cryoxplorer.optimization.planning import multi_gpu_enabled
        from cryoxplorer.relaxation.config import get_relaxation_config
        from cryoxplorer.workflow import RunOptions

        defaults = get_relaxation_config().to_dict()
        del defaults["calculator"]
        return {
            "core": __version__,
            "directory": str(Path(sys.executable).parent.parent),
            "features": [
                "node_resources",
                "slurm_resources",
                "usage",
                "storage",
                "experiment_files",
                "composition_layout",
                "replay_selection",
                "purge_experiment",
                "diagnostics",
                "registrations",
                "generator_forms",
                "generator_targets",
                "shared_generator_profiles",
                "generator_project_discovery",
                "cpu_budget",
                "auto_optimize",
                *(["slurm_multi_gpu"] if multi_gpu_enabled() else []),
            ],
            "python": sys.version.split()[0],
            "workspace": str(self.workspace),
            "history": list(map(str, self.history)),
            "slurm_only": self.slurm_only,
            "supervisor": "systemd" if self.systemd else "session",
            "cpus": len(os.sched_getaffinity(0)),
            "tools": {
                name: bool(shutil.which(name))
                for name in (
                    "ap",
                    "airss.pl",
                    "buildcell",
                    "taskset",
                    "sbatch",
                    "squeue",
                    "sacct",
                    "scancel",
                    "srun",
                    "nvidia-smi",
                )
            }
            | {"libcudart.so": _cuda_runtime_visible() if runtime_probe else None},
            "packages": {
                name: _package(name)
                for name in ("airsspy", "symmetrix", "symmetrix-xl", "mace-torch", "pyxtal", "torch-sim-atomistic")
            },
            "models": {name: path.is_file() for name, path in self.models.items()},
            "model_backends": self.model_backends,
            "references": list(self.references),
            "profiles": [
                {
                    "name": name,
                    "generator": p["generator"],
                    "kind": p.get("kind", "formula"),
                    "available": p["path"].is_file(),
                }
                for name, p in self.profiles.items()
                if "path" in p
            ],
            "generators": {
                name: {
                    "kind": spec.kind,
                    "modes": spec.modes,
                    "devices": spec.devices,
                    "external": spec.requires_external_python,
                }
                for name, spec in GENERATORS.items()
            },
            "backends": list(PRESETS),
            "relaxation": defaults,
            "timeout": RunOptions().candidate_timeout,
            "seed": (DEFAULT_CONFIG_DIR / "ref_seed.cell").read_text(encoding="utf-8"),
        }
