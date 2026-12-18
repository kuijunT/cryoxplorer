"""Read-only dependency checks scoped to the selected generator, backend and execution site."""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from cryoxplorer.agent.generators import EXTERNAL, PARAMETERS, profile_data, trusted_python
from cryoxplorer.agent.node import _gpus
from cryoxplorer.agent.resources import Resources, _package
from cryoxplorer.config.generators import normalize_generator_config
from cryoxplorer.generation.registry import GENERATORS, generator_assets
from cryoxplorer.generation.tcsp.config import tcsp_resource_paths
from cryoxplorer.relaxation.config import PRESETS
from cryoxplorer.store import digest, now

BASE = {"ase": "", "mp-api": "", "pandas": "", "pymatgen": "", "rich": "", "PyYAML": ">=6.0"}
PACKAGES = {
    "airss": {"airsspy": ""},
    "pyxtal": {"pyxtal": "==1.1.5"},
    "tcsp": {
        "torch": ">=2.6",
        "transformers": "==5.22.1",
        "tokenizers": "==0.23.1",
        "safetensors": "==0.8.0",
        "huggingface-hub": "==1.31.0",
        "click": "==8.4.2",
    },
    "ase": {"ase": "", "mace-torch": "", "torch": ""},
    "symmetrix": {"symmetrix": "", "mace-torch": "", "torch": ""},
    "torch_sim": {"torch-sim-atomistic": "", "mace-torch": "", "torch": ""},
}
SLURM_TOOLS = ("sbatch", "squeue", "sacct", "scancel")
# Validated release artifacts recorded in reports/preparation/p4-20261118.
CHECKPOINTS = {
    ("mattergen", "chemical_system"): "4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e",
    ("mattergen", "unconditional"): "81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef",
    ("crystalflow", "formula"): "b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2",
    ("crystalflow", "unconditional"): "abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780",
}


def _version(value, requirement):
    if not value:
        return False
    if requirement.startswith("=="):
        return value.split("+")[0] == requirement[2:]
    if requirement.startswith(">="):
        numbers = re.match(r"(\d+)\.(\d+)", value)
        return bool(numbers and tuple(map(int, numbers.groups())) >= tuple(map(int, requirement[2:].split("."))))
    return True


def _ap_interface(operation, required):
    """Inspect the installed AP command grammar without starting a calculation."""
    executable = shutil.which("ap")
    if not executable:
        return False, "ap"
    try:
        result = subprocess.run(
            [executable, "run", operation, "--help"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, ""
    missing = [flag for flag in required if flag not in result.stdout]
    return result.returncode == 0 and not missing, " ".join(missing) or "ap run " + operation


def _inspect_python(python):
    """Query one selected interpreter with a fixed command. Never initialize GPU inference."""
    script = """
import json, platform, sys
from importlib.metadata import distributions
packages = {d.metadata["Name"].lower().replace("_","-"):d.version for d in distributions() if d.metadata["Name"]}
print(json.dumps([platform.python_version(), sys.prefix, packages]))
"""
    result = subprocess.run([python, "-I", "-B", "-c", script], capture_output=True, text=True, timeout=12, check=True)
    return json.loads(result.stdout)


def _torch_cuda(python):
    # The build tag is a literal in torch/version.py. Read it without importing
    # Torch or initializing a GPU on the login node.
    script = """
import ast
from importlib.metadata import distribution
source = distribution("torch").locate_file("torch/version.py")
tree = ast.parse(source.read_text())
for node in tree.body:
    if isinstance(node,(ast.Assign,ast.AnnAssign)):
        field = node.targets[0] if isinstance(node,ast.Assign) else node.target
        if getattr(field,"id",None) == "cuda":
            print(ast.literal_eval(node.value) or "cpu")
            break
else:
    raise ValueError("Unknown torch build")
"""
    result = subprocess.run([python, "-I", "-B", "-c", script], capture_output=True, text=True, timeout=20, check=True)
    return result.stdout.strip()


def _check_adapters(spec: dict) -> None:
    """Detect stale external installations before allocating a GPU, without importing model code."""
    config = spec.get("generator_config", {})
    expected = config.get("external_files")
    if not expected or spec["mode"] == "replay":
        return
    # Names come only from the registered generator. Use the same isolated interpreter
    # as the bridge, which will independently recheck these files at execution time.
    script = """
import importlib.util, json, sys
paths = []
for name in sys.argv[1:]:
    module = importlib.util.find_spec(name)
    paths.append(module.origin if module else None)
print(json.dumps(paths))
"""
    command = [config["runtime"]["python"], "-I", "-B", "-c", script, *(Path(n).stem for n in expected)]
    info = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
    origins = json.loads(info.stdout)
    for name, origin in zip(expected, origins, strict=True):
        if not origin or not Path(origin).is_file() or digest(Path(origin)) != digest(Path(expected[name])):
            raise ValueError(
                f"Missing or mismatched external adapter {name}. "
                "Install the matching cryoxplorer-generators wheel in the selected generator environment."
            )


def _gpu_count(gres: str) -> int:
    """Count explicit Slurm GPU requests, allowing unrelated generic resources."""
    total = 0
    for item in gres.split(","):
        if item.split(":", 1)[0] == "gpu":
            match = re.fullmatch(r"gpu(?::[^,:]+)?:([1-9][0-9]*)", item)
            if not match:
                raise ValueError("Set a Slurm GPU allocation such as gpu:1")
            total += int(match[1])
    return total


def _valid_gres(value):
    """Use the scheduler planner's GPU parser for both previews and diagnostics."""
    try:
        return bool(_gpu_count(value))
    except ValueError:
        return False


def verify_external(config, name, mode):
    """Compare the selected environment to its inventory, before allocating a GPU."""
    python = config["runtime"]["python"]
    trusted_python(python)
    version, prefix, installed = _inspect_python(python)
    if (
        not _version(version, ">=3.10")
        or Path(prefix).resolve() == Path(sys.prefix).resolve()
        or Path(prefix).resolve() != Path(python).parent.parent.resolve()
    ):
        raise ValueError("Select an independent Python >=3.10")
    expected = json.loads(Path(config["environment_file"]).read_text())["versions"]
    if not expected or not installed.get("torch"):
        raise ValueError("Missing torch or dependency inventory")
    required = {"torch-geometric", "pymatgen", "ase", "hydra-core", "numpy"}
    required.add("pytorch-lightning" if name == "mattergen" else "lightning")
    if missing := required - installed.keys():
        raise ValueError("Missing packages: " + ", ".join(sorted(missing)))
    mismatched = [k for k, v in expected.items() if v is not None and installed.get(k.lower().replace("_", "-")) != v]
    if mismatched:
        raise ValueError("Dependency mismatch: " + ", ".join(mismatched[:12]))
    _check_adapters({"mode": "generate", "generator_config": config})
    if name == "crystalflow" and config["predict_types"] != (mode == "unconditional"):
        raise ValueError("CrystalFlow checkpoint and mode do not match")
    if name == "mattergen" and Path(config["model_dir"]).name != (
        "mattergen_base" if mode == "unconditional" else mode
    ):
        raise ValueError("MatterGen checkpoint and mode do not match")
    return version, installed["torch"]


def _files(name, data):
    """Enumerate required resources without importing any scientific model."""
    if name == "tcsp":
        paths = tcsp_resource_paths(data)
        yield from paths.items()
        yield "vocab.txt", paths["tokenizer_dir"] / "vocab.txt"
        yield "config.json", paths["model_dir"] / "config.json"
        yield (
            "checkpoint",
            next(
                (
                    p
                    for p in (paths["model_dir"] / "model.safetensors", paths["model_dir"] / "pytorch_model.bin")
                    if p.is_file()
                ),
                None,
            ),
        )
    else:
        yield "python", Path(data["runtime"]["python"])
        yield "environment_file", Path(data["environment_file"])
        yield "source_root", Path(data["source_root"]) / ("mattergen" if name == "mattergen" else "diffcsp")
        model = Path(data["model_dir"])
        if name == "mattergen":
            yield "config.yaml", model / "config.yaml"
            yield "checkpoint", model / "checkpoints/last.ckpt"
        else:
            for filename in ("hparams.yaml", "lattice_scaler.pt", "prop_scalers.pt", "prop_scaler.pt"):
                yield filename, model / filename
            weights = list(model.glob("*.ckpt"))
            yield "checkpoint", weights[0] if len(weights) == 1 else None


def checkpoint_digest(name, config, hashes):
    """Read the checkpoint hash already computed by the shared planner."""
    checkpoint = dict(_files(name, config))["checkpoint"]
    return hashes.get(str(checkpoint.resolve())) if checkpoint else None


def _available(key, path):
    if not path or (key != "python" and path.is_symlink()) or not os.access(path, os.R_OK):
        return False
    if key in {"template_dir", "model_dir", "tokenizer_dir", "source_root"}:
        return path.is_dir()
    if not path.is_file() or not path.stat().st_size:
        return False
    if key == "python":
        return os.access(path, os.X_OK)
    if key == "checkpoint":
        with path.open("rb") as stream:
            return not stream.read(128).startswith(b"version https://git-lfs")
    return True


def _profile_checks(add, name, profile, mode, deep):
    """Keep a bad or incomplete profile local to its own generator."""
    try:
        data, rows, options = profile_data(profile)
        actual = profile.get("mode") or (rows[0]["generation_mode"] if rows else "formula")
        add("mode", not mode or actual == mode, actual, mode)
        mode = mode or actual
        if name == "airss":
            seed = Path(data.get("seed_cell", "ref_seed.cell"))
            add("seed_cell", _available("seed_cell", seed), str(seed))
            return
        if name == "pyxtal":
            if deep:
                normalize_generator_config(name, data, Path("generator.yaml"), runtime_options=options)
                add("configuration", True)
            return
        paths = dict(_files(name, data))
        for key, path in paths.items():
            add(key, _available(key, path), str(path) if path else "")
        if name in EXTERNAL:
            add(
                "device",
                data.get("runtime", {}).get("device") == "cuda",
                data.get("runtime", {}).get("device", "cpu"),
                "cuda",
            )
        if not deep:
            if name in EXTERNAL:
                add("adapter", None)
            return
        values = PARAMETERS[name] | data
        if name == "tcsp":
            options = {"topn": values.pop("topn")} | options
        config = normalize_generator_config(name, values, Path("generator.yaml"), runtime_options=options)
        if name in EXTERNAL:
            version, torch = verify_external(config, name, mode)
            add("Python", True, version, ">=3.10")
            add("adapter", True, "SHA-256")
            add("torch", True, torch)
            add("source_commit", True, config["source_commit"])
            cuda = _torch_cuda(config["runtime"]["python"])
            add("torch.cuda", cuda != "cpu", cuda, "CUDA")
        hashes = generator_assets(name, config)
        expected = CHECKPOINTS.get((name, mode))
        if expected:
            actual_hash = checkpoint_digest(name, config, hashes)
            add("SHA-256", actual_hash == expected, actual_hash, expected)
        else:
            add("SHA-256", True, str(len(hashes)))
    except subprocess.TimeoutExpired:
        add("timeout", None)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OSError,
        ImportError,
        RuntimeError,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as error:
        add(
            "configuration",
            False,
            str(error)[:280] if isinstance(error, (OSError, ValueError)) else type(error).__name__,
        )


def _packages(add, group, name, items, required):
    for key, rule in items.items():
        version = _package(key)
        add(group, name, key, _version(version, rule), required, version, rule)


def _base(add, resources, caps, slurm, cuda):
    """Check the shared Linux host and the direct CPU execution path."""
    tools = caps["tools"]
    add("base", "core", "Linux", sys.platform == "linux", True, platform.system())
    add("base", "core", "Python", sys.version_info >= (3, 12), True, caps["python"], ">=3.12")
    add("base", "core", "Core", True, True, caps["core"])
    _packages(add, "base", "core", BASE, True)
    parent = resources.workspace
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    add(
        "base",
        "core",
        "workspace",
        parent.is_dir() and os.access(parent, os.W_OK | os.X_OK),
        True,
        str(resources.workspace),
        action="configure",
    )
    add("base", "core", "taskset", tools["taskset"], not slurm and not cuda, shutil.which("taskset"))
    if resources.slurm_only:
        add("base", "core", "slurm_only", slurm, True, action="configure")


def _interfaces(add, gen, backend, profile):
    """Check the implementation needed for the selected type of candidate."""
    if gen == "pyxtal" and not profile and _package("pyxtal"):
        try:
            config = normalize_generator_config(gen, PARAMETERS[gen], Path("generator.yaml"))
            hashes = generator_assets(gen, config)
            add("generators", gen, "SHA-256", True, True, str(len(hashes)))
        except (OSError, ImportError, ValueError) as error:
            add("generators", gen, "configuration", False, True, str(error)[:280])
    if gen == "airss":
        required_flags = ["--seed", "--nmax", "--walltime-buffer", "--workdir"]
        if not backend:
            required_flags.append("--build-only")
        ok, value = _ap_interface("search", required_flags)
        add("generators", "airss", "AP CLI", ok, True, value, " ".join(required_flags))
    elif backend:
        required_flags = ["--cell", "--workdir", "--code"]
        if backend == "torch_sim":
            required_flags.extend(["--batch-size", "--device"])
        ok, value = _ap_interface("relax", required_flags)
        add("relaxation", backend, "AP CLI", ok, True, value, " ".join(required_flags))


def _generators(add, resources, tools, gen, mode, profile, *, deep, task_only):
    """Resolve each generator independently, including multiple site profiles."""
    for name in GENERATORS:
        active = gen == name
        if task_only and not active:
            continue
        _packages(add, "generators", name, PACKAGES.get(name, {}), active)
        if name == "airss":
            for key in ("ap", "buildcell", "airss.pl"):
                add("generators", name, key, tools[key], active and key != "airss.pl", shutil.which(key))
        profiles = {k: v for k, v in resources.profiles.items() if v["generator"] == name}
        selected = profile if active else ""
        if name in EXTERNAL | {"tcsp"} and (not profiles or active and not selected):
            add("generators", name, "profile", "unregistered", active, action="register")
        if selected and selected not in profiles:
            add("generators", name, "profile", False, True, selected, action="register")
        for key, preset in profiles.items():
            chosen = active and key == selected
            if task_only and not chosen:
                continue

            def record(field, ok, value="", expected="", *, site=key, method=name, required=chosen):
                add(
                    "generators",
                    method,
                    field,
                    ok,
                    required,
                    value,
                    expected,
                    site,
                    "diagnose" if ok is None else "register",
                    site if method in EXTERNAL else "core",
                )

            _profile_checks(record, name, preset, mode if chosen else preset.get("mode", ""), deep and chosen)


def _relaxation(add, resources, tools, backend, model, device, *, deep, task_only):
    """A registered checkpoint only satisfies backends it was registered for."""
    for name, packages_needed in ((b, PACKAGES[b]) for b in PRESETS):
        active = backend == name
        if task_only and not active:
            continue
        _packages(add, "relaxation", name, packages_needed, active)
        add("relaxation", name, "ap", tools["ap"], active, shutil.which("ap"))
        _packages(add, "relaxation", name, {"airsspy": ""}, active)
        if name == "symmetrix":
            version = _package("symmetrix-xl")
            add("relaxation", name, "symmetrix-xl", bool(version), active and device == "cuda", version)
        if name == "ase" and active:
            add("relaxation", name, "CPU", device == "cpu", True, device, "cpu", action="configure")
        models = {k: p for k, p in resources.models.items() if resources.model_backends.get(k, name) == name}
        if not models or active and model not in models:
            add("relaxation", name, "model", "unregistered", active, action="register")
        for key, path in models.items():
            if task_only and key != model:
                continue
            try:
                ok = _available("checkpoint", path)
            except OSError:
                ok = False
            add("relaxation", name, "model", ok, active and model == key, str(path), profile=key, action="register")
            if deep and active and model == key and ok:
                add("relaxation", name, "SHA-256", True, True, digest(path), profile=key)


def _scheduler(add, tools, gres, slurm, cuda, compute):
    for key in (*SLURM_TOOLS, "srun"):
        add(
            "slurm",
            "slurm",
            key,
            tools[key],
            slurm and key != "srun" and not compute,
            shutil.which(key),
            environment="system",
        )
    if cuda and slurm and not compute:
        add(
            "slurm",
            "slurm",
            "gres",
            _valid_gres(gres),
            True,
            gres,
            "gpu:1",
            action="configure",
        )


def _accelerators(add, tools, *, remote, cuda, relax_cuda, needs_library, deep):
    """A login node cannot establish driver visibility on the allocated node."""
    if cuda and not remote:
        devices, reason = _gpus()
        add(
            "gpu",
            "gpu",
            "visible_gpus",
            None if reason == "unavailable" else bool(devices),
            True,
            str(len(devices)),
            ">=1",
        )
    for key in ("nvidia-smi", "libcudart.so"):
        required = cuda if key == "nvidia-smi" else needs_library
        add("gpu", "gpu", key, None if remote else tools[key], required, action="probe" if remote else "install")
    torch_cuda = None
    if deep and relax_cuda:
        try:
            torch_cuda = _torch_cuda(sys.executable)
        except (OSError, subprocess.SubprocessError):
            torch_cuda = None
    add(
        "gpu",
        "gpu",
        "torch.cuda",
        None if torch_cuda is None else torch_cuda != "cpu",
        relax_cuda,
        torch_cuda,
        "CUDA",
        action="install" if torch_cuda == "cpu" else "diagnose",
    )


def inspect_environment(resources: Resources, data: dict, *, caps=None, compute=False):
    """Return scoped rows with required flags. Unknown compute-node facts never veto Slurm."""
    target = data.get("target", {})
    if (
        set(data) - {"target", "deep", "task_only"}
        or type(data.get("deep", False)) is not bool
        or type(data.get("task_only", False)) is not bool
        or not isinstance(target, dict)
    ):
        raise ValueError("Invalid diagnostics request")
    if set(target) - {"generator", "mode", "operation", "backend", "device", "slurm", "model", "profile", "gres"}:
        raise ValueError("Unknown task requirements")
    deep = data.get("deep", False)
    gen = target.get("generator", "airss")
    operation = target.get("operation", "generate")
    backend = target.get("backend", "symmetrix")
    device = target.get("device", "cpu")
    slurm = target.get("slurm", resources.slurm_only)
    if (
        gen not in GENERATORS
        or backend not in PRESETS
        or operation not in {"generate", "search", "replay"}
        or device not in {"cpu", "cuda"}
        or type(slurm) is not bool
    ):
        raise ValueError("Invalid diagnostic target")
    mode = target.get("mode") or GENERATORS[gen].modes[0]
    if mode not in GENERATORS[gen].modes:
        raise ValueError(f"Unsupported {gen} mode")
    generates = operation != "replay"
    relaxes = operation != "generate"
    cuda = generates and gen in EXTERNAL or relaxes and device == "cuda"
    task_only = compute or data.get("task_only", False)
    needs_library = relaxes and backend == "symmetrix" and device == "cuda"
    caps = caps or resources.capabilities(runtime_probe=not task_only or needs_library and not slurm)
    tools = caps["tools"]
    checks = []

    def add(
        group,
        component,
        key,
        ok,
        required,
        value: str | None = "",
        expected="",
        profile="",
        action="install",
        environment="core",
    ):
        if task_only and not required:
            return
        if ok is None:
            state = "unknown"
        elif ok == "unregistered":
            state = "unregistered"
        else:
            state = "ready" if ok else "missing"
        checks.append(
            dict(
                group=group,
                component=component,
                key=key,
                state=state,
                required=required,
                value=value or "",
                expected=expected,
                profile=profile,
                action=action,
                environment=environment,
            )
        )

    profile = target.get("profile", "")
    generator = gen if generates else None
    relaxation = backend if relaxes else None
    _base(add, resources, caps, slurm, cuda)
    if deep:
        _interfaces(add, generator, relaxation, profile)
    _generators(add, resources, tools, generator, mode, profile, deep=deep, task_only=task_only)
    _relaxation(add, resources, tools, relaxation, target.get("model"), device, deep=deep, task_only=task_only)
    _scheduler(add, tools, target.get("gres", ""), slurm, cuda, compute)
    if not task_only or cuda:
        _accelerators(
            add,
            tools,
            remote=slurm and not compute,
            cuda=cuda,
            relax_cuda=relaxes and device == "cuda",
            needs_library=needs_library,
            deep=deep,
        )
    return {"checks": checks, "timestamp": now(), "node": platform.node(), "deep": deep}
