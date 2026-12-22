"""Explicitly synthetic, offline workbench tutorial. No SSH, filesystem imports or scientific jobs."""

import hashlib
import json
import math
import re
from collections import Counter
from datetime import UTC, datetime, timedelta

from matcsg_client.cache import Index
from matcsg_client.settings import utc

SEED = "#SYMMOPS=1-4\n#NFORM=1-4\n#SLACK=0.25\n#COMPACT\n"
DEMO_CPUS = 32
EXAMPLES = (
    ("Si · 01", ["Si"], 500, 430, "STOPPED"),
    ("SrTiO3 · 02", ["SrTiO3", "BaTiO3", "CaTiO3"], 600, 600, "DONE"),
    ("C · 03", ["C", "Si", "Ge"], 1000, 1000, "DONE"),
    ("NaCl · 04", ["NaCl", "MgO", "KCl", "LiF"], 1200, 1200, "DONE"),
    ("CaTiO3 · 05", ["CaTiO3", "SrTiO3"], 1500, 780, "RUNNING"),
)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _row(task, i, generated):
    n = int(_digest([task, i])[:8], 16)
    status = "GENERATED" if generated else "CONVERGED"
    if n % 29 == 0:
        status = "INVALID"
    elif n % 7 == 0 and not generated:
        status = "NONCONVERGED"
    base = -4.3 - (ord(task[0]) % 7) / 5
    value = base + 0.45 * (n % 997 / 997) ** 2 + 0.13 * math.exp(-i / 80)
    return {
        "task": task,
        "composition": task,
        "attempt": i,
        "candidate": f"{task}-{i:05d}",
        "status": status,
        "enthalpy": value if status in {"CONVERGED", "NONCONVERGED"} else None,
        "atoms": len(_cell(task, i)["elements"]),
        "committed": None,
        "checksum": _digest([task, i]),
        "trajectory": False,
        "initial": True,
        "result": status in {"CONVERGED", "NONCONVERGED"},
    }


def _cell(task, i, initial=False):
    """Use illustrative unit cells only. The demo never exports structure files."""
    symbols = re.findall("[A-Z][a-z]?", task)
    if re.fullmatch(r"[A-Z][a-z]?[A-Z][a-z]?O3", task):
        points = [[0, 0, 0], [0.5, 0.5, 0.5], [0, 0.5, 0.5], [0.5, 0, 0.5], [0.5, 0.5, 0]]
        symbols += ["O", "O"]
        size = 3.905
    elif not any(x.isdigit() for x in task) and len(symbols) <= 2:
        points = [[0, 0, 0], [0, 0.5, 0.5], [0.5, 0, 0.5], [0.5, 0.5, 0]]
        shift = 0.25 if len(symbols) == 1 else 0.5
        points += [[(x + shift) % 1 for x in p] for p in points]
        symbols = [symbols[0]] * 4 + [symbols[-1]] * 4
        size = 5.43 if shift == 0.25 else 5.64
    else:
        symbols = [elem for elem, n in re.findall(r"([A-Z][a-z]?)(\d*)", task) for _ in range(int(n or 1))]
        side = math.ceil(len(symbols) ** (1 / 3))
        points = [[(index // (side**axis) % side) / side for axis in range(3)] for index in range(len(symbols))]
        size = 2.3 * side
    if initial:
        points = [[x + 0.05 * math.sin(i + j + k) for k, x in enumerate(p)] for j, p in enumerate(points)]
        size *= 1.05
    return {
        "lattice": [[size, 0, 0], [0, size, 0], [0, 0, size]],
        "positions": points,
        "volume": size**3,
        "elements": symbols,
    }


def formula_report(formulas):
    """Validate simple demo formulas only; the scientific parser runs on the computing host."""
    return [
        value
        if isinstance(value, str)
        and len(value) <= 128
        and re.fullmatch(r"(?:[A-Z][a-z]?(?:[1-9]\d{0,2})?)+", value)
        and sum(int(n or 1) for n in re.findall(r"[A-Z][a-z]?(\d*)", value)) <= 128
        else None
        for value in formulas
    ]


def _resources(settings, systems, budget):
    """Check the same direct-execution limits against a synthetic CPU inventory."""
    options, relax = settings["options"], settings["relaxation"]
    workers = settings.get("workers", 1)
    omp, mkl = relax.get("omp_num_threads", 1), relax.get("mkl_num_threads", 1)
    for count in (workers, omp, mkl, options.get("chunk_size", 1), relax.get("batch_size", 1)):
        if type(count) is not int or count < 1:
            raise ValueError("Resource counts must be positive integers")
    for key in ("candidate_timeout", "max_running_time"):
        if key in options:
            value = options[key]
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{key} must be positive and finite")
    size = min(options.get("chunk_size", 1), options["num_structures"])
    if not math.isfinite(options.get("candidate_timeout", 600) * size):
        raise ValueError("The timeout for one chunk must be finite")
    if settings.get("slurm") is not None:
        raise ValueError("Demo supports direct execution only")
    if budget is not None and (type(budget) is not int or budget < 1):
        raise ValueError("cpu_budget must be a positive integer")
    limit = min(DEMO_CPUS, budget or DEMO_CPUS)
    threads = max(omp, mkl)
    concurrent = min(systems, workers)
    uses_cuda = bool(relax.get("backend")) and relax.get("device", "cpu").startswith("cuda")
    if uses_cuda and workers != 1:
        raise ValueError("A local single GPU run requires workers=1")
    demand = concurrent * threads
    if demand > limit:
        raise ValueError(f"CPU budget exceeded: {demand} required, {limit} allowed, {threads} per task")
    return {
        "threads": threads,
        "uses_cuda": uses_cuda,
        "workers": workers,
        "concurrent": concurrent,
        "generation_device": "cpu",
        "generation_threads": threads,
        "cpu_limit": limit,
        "cpu_budget": budget,
    }


def validate(data):
    """Demonstrate field validation without claiming that a scientific installation is available."""
    settings = data["settings"]
    values = settings.get("formulas")
    if not isinstance(values, list) or not values or len(values) > 10000 or None in formula_report(values):
        raise ValueError("Demo requires simple formulas such as Si, NaCl or SrTiO3")
    formulas = list(dict.fromkeys(values))
    if not isinstance(settings.get("options"), dict) or not isinstance(settings.get("relaxation"), dict):
        raise ValueError("Expected experiment options and relaxation settings")
    n = settings["options"].get("num_structures")
    if (
        not isinstance(settings.get("name"), str)
        or not 0 < len(settings["name"].strip()) <= 150
        or not isinstance(settings.get("seed", SEED), str)
        or settings["relaxation"].get("backend") not in (None, "symmetrix")
    ):
        raise ValueError("Invalid demo name, seed or backend")
    if type(n) is not int or n < 1 or n * len(formulas) > 100000:
        raise ValueError("Choose 1–100,000 sample candidates")
    budget = data.get("cpu_budget")
    resources = _resources(settings, len(formulas), budget)
    lines = [s for s in settings.get("seed", SEED).splitlines() if not s.lstrip().upper().startswith("#FORMULA=")]
    return {
        "id": data["id"],
        "systems": formulas,
        "normalized": settings["formulas"],
        "attempts": n * len(formulas),
        "generator": "airss",
        "mode": "search" if settings["relaxation"].get("backend") else "generate",
        "seed": "\n".join([f"#FORMULA={formulas[0]}", *lines, ""]),
        "config_hash": _digest(settings),
        "preview": _digest([settings, data["id"]] if budget is None else [settings, data["id"], budget]),
        "run_dir": "demo://" + data["id"],
        "output_dir": "demo://",
        "resources": resources,
    }


def _advance(index, entry, target, state):
    uid = entry["id"]
    progress = entry.get("state") or {}
    tasks = []
    for j, key in enumerate(entry["systems"]):
        prior = progress["tasks"][j] if progress.get("tasks") else {}
        rows = [_row(key, i, entry["mode"] == "generate") for i in range(prior.get("attempted", 0) + 1, target + 1)]
        counts = Counter(prior.get("statuses", {})) + Counter(row["status"] for row in rows)
        tasks.append(
            {
                "formula": key,
                "status": state,
                "attempted": target,
                "converged": counts["CONVERGED"],
                "failed": target - counts["CONVERGED"] - counts["GENERATED"],
                "generated": counts["GENERATED"],
                "statuses": dict(counts),
                "wall_seconds": target * 0.83,
            }
        )
        index.insert(uid, {"rows": rows, "cursor": {}, "more": False})
    index.status(uid, {"status": state, "updated": utc(), "tasks": tasks, "scheduler_errors": []})


def create(index, data, initial=0, state="RUNNING", age=0):
    checked = validate(data)
    uid, settings = data["id"], data["settings"]
    if data["preview"] != checked["preview"]:
        raise ValueError("Demo configuration changed")
    previous = next((e for e in index.list() if e["id"] == uid), None)
    if previous:
        if previous["environment"] != "demo" or previous["config_hash"] != checked["config_hash"]:
            raise ValueError("Duplicate experiment ID")
        return previous
    entry = {
        **checked,
        "settings": settings,
        "run_id": uid,
        "imported": False,
        "name": settings["name"],
        "created": (datetime.now(UTC) - timedelta(hours=age)).isoformat(),
        "backend": settings["relaxation"].get("backend"),
        "pressure": settings["relaxation"].get("pressure_gpa"),
        "software": {"demo": True},
        "model_hashes": [],
        "task_run": False,
    }
    if initial:
        # The five bundled histories illustrate scheduler allocations, not a user preflight.
        entry.pop("resources")
    index.register("demo", entry)
    _advance(index, entry, initial, state)
    return index.entry(uid)


def samples(index: Index):
    """Seed the isolated tutorial workspace once."""
    if any(row["environment"] == "demo" for row in index.list()):
        return
    for i, (name, formulas, n, initial, state) in enumerate(EXAMPLES):
        data = {
            "id": _digest(name)[:32],
            "settings": {
                "name": name,
                "formulas": formulas,
                "seed": SEED,
                "workers": 1,
                "options": {"num_structures": n},
                "relaxation": {"backend": "symmetrix", "model": "MACE", "pressure_gpa": 0.001},
            },
        }
        create(index, {**data, "preview": validate(data)["preview"]}, initial, state, (len(EXAMPLES) - i) * 2)


def update(index, entry, op):
    status = entry["state"]["status"]
    n = entry["settings"]["options"]["num_structures"]
    current = entry["state"]["tasks"][0]["attempted"]
    if op == "stop":
        status = "STOPPED"
    elif op == "resume":
        status = "RUNNING"
    elif status == "RUNNING":
        current = min(n, current + max(1, n // 120 if entry["name"] == EXAMPLES[-1][0] else n // 8))
        status = "DONE" if current == n else "RUNNING"
    _advance(index, entry, current, status)
    return index.entry(entry["id"])


def structure(row):
    response = {"initial": _cell(row["task"], row["attempt"], True)}
    if row["result"]:
        response["relaxed"] = _cell(row["task"], row["attempt"])
    return response


def capabilities():
    return {
        "workspace": "demo://",
        "core": "DEMO",
        "features": ["node_resources", "usage", "cpu_budget"],
        "python": "—",
        "tools": {},
        "packages": {},
        "models": {"MACE": True},
        "cpus": DEMO_CPUS,
        "supervisor": "demo",
        "references": [],
        "slurm_only": False,
        "profiles": [],
        "backends": ["symmetrix"],
        "seed": SEED,
        "timeout": 600,
        "relaxation": {
            "backend": "symmetrix",
            "optimizer": "FIRE",
            "fmax": 0.1,
            "pressure_gpa": 0.001,
            "max_iterations": 200,
            "omp_num_threads": 1,
            "mkl_num_threads": 1,
            "keep": False,
            "batch_size": 1,
            "device": "cpu",
        },
    }


def node():
    """Return an explicitly synthetic login node for the offline tutorial."""
    instant = datetime.now(UTC).timestamp()
    phase = math.sin(instant / 15)
    return {
        "demo": True,
        "timestamp": instant,
        "host": "demo-01",
        "os": "Linux · DEMO",
        "python": "—",
        "cpu": "Demo CPU",
        "cores": DEMO_CPUS,
        "busy": round(35 + 10 * phase, 1),
        "memory": 128 * 2**30,
        "available": int((78 - 3 * phase) * 2**30),
        "disk_free": 954 * 2**30,
        "disk_path": "demo://",
        "gpus": [
            {
                "name": "Demo GPU",
                "index": 0,
                "utilization": round(68 + 17 * phase),
                "used": 12 * 2**30,
                "total": 24 * 2**30,
            }
        ],
        "gpu_status": None,
        "slurm": False,
        "cpu_limit": None,
        "memory_limit": None,
        "memory_current": None,
    }


def usage(entry):
    """Build a repeatable simulated history without registering SSH hosts or opening files."""
    now = datetime.now(UTC).timestamp()
    state = entry["state"]
    active = state["status"] == "RUNNING"
    end = int(now // 5) * 5 if active else datetime.fromisoformat(state["updated"]).timestamp()
    items = []
    jobs = []
    resources = entry.get("resources", {})
    if "concurrent" not in resources:
        resources = {}  # Earlier tutorial records had fixed placeholder values.
    threads = resources.get("threads", 2)
    concurrent = resources.get("concurrent", len(entry["systems"]))
    gpu = resources.get("uses_cuda", entry["mode"] != "generate")
    for index, name in enumerate(entry["systems"]):
        row = state["tasks"][index]
        elapsed = max(5, round(row["wall_seconds"] / 5) * 5)
        # Simulate waves of at most the checked concurrency, including on reconnect.
        finish = end - (index // concurrent) * elapsed
        start = finish - elapsed
        running = active and index < concurrent
        points = []
        cpu = 0
        # Large tutorial batches remain bounded even with very high requested counts.
        step = max(5, math.ceil(elapsed / 5000) * 5)
        for j, left in enumerate(range(0, elapsed, step)):
            t = start + left
            phase = (t / 13 if active else j / 3) + index * 4
            wave = math.sin(phase) + math.sin(3 * phase) / 4
            span = min(step, elapsed - left)
            usage = threads * (0.73 + 0.16 * wave + 0.055 * math.sin(phase / 2))
            cpu += usage * span
            points.append(
                dict(
                    time=t,
                    dt=span,
                    seq=j + 1,
                    cpu=usage,
                    rss=int((3.3 + 0.28 * wave + 0.2 * index) * 2**30),
                    sm=round(70 + 18 * wave) if gpu else None,
                    vram=int((6.1 + 0.3 * math.sin(phase / 3) + 0.2 * index) * 2**30) if gpu else None,
                )
            )
        summary = {
            "instance": _digest([entry["id"], index])[:32],
            "index": index,
            "task": name,
            "start": start,
            "through": finish,
            "end": None if running else finish,
            "cpu_seconds": cpu,
            "cpus": threads,
            "uses_gpu": gpu,
            "node": "demo-01",
            "gpu_names": ["Demo GPU"] if gpu else [],
            "status": row["status"],
        }
        items.append({"summary": summary, "points": points})
        if resources:
            continue
        jobs.append(
            {
                "job": f"DEMO_{index}",
                "index": index,
                "state": row["status"],
                "node": "demo-01",
                "cpus": threads,
                "gpus": int(gpu),
                "submit": start - 24,
                "start": start,
                "end": summary["end"],
                "seconds": elapsed,
                "cpu_seconds": None,
                "suspended": 0,
            }
        )
    return {"items": items, "jobs": jobs, "warnings": [], "timestamp": now, "synced": now, "resumes": []}
