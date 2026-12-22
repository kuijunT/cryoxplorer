"""Validate Si benchmark artifacts and export tabular, trace and Slurm evidence."""

import argparse
import csv
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from matcsg.store.commits import parse_res
from scripts.benchmark_compute_stages import checked, read

STAGES = {
    "configure": "01_config",
    "verify_assets": "01_config",
    "prepare_batch": "03_prepare",
    "worker": "03_prepare",
    "dispatch": "04_ap",
    "ap": "04_ap",
    "imports": "05_import",
    "buildcell": "06_airss",
    "cell": "07_cell",
    "model": "08_model",
    "extract": "08_model",
    "resolve": "09_init",
    "calculator": "09_init",
    "jit": "10_jit",
    "first": "11_first",
    "fire": "12_fire",
    "candidate": "12_fire",
    "trajectory": "12_fire",
    "evaluate": "12_fire",
    "neighbors": "12_fire",
    "mace": "12_fire",
    "collect": "12_fire",
    "res": "13_res",
    "ingest": "14_commit",
    "checkpoint": "15_status",
}


def csv_table(path, rows):
    """Write reproducible CSV with blank fields for unmeasured values."""
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(v, ".10g") if isinstance(v, float) else v for k, v in row.items()})


def parse_log(path):
    """Read the AP ledger and FIRE iteration counts from the regular log."""
    calls = []
    steps = []
    warnings = 0
    for line in path.read_text(errors="replace").splitlines():
        if "Kokkos::Cuda ERROR" in line:
            warnings += 1
        if line.startswith("FIRE:"):
            step = int(line.split()[1])
            if step == 0:
                steps.append(0)
            else:
                steps[-1] = step
        if line.startswith('{"event": "ap_start"'):
            start = json.loads(line)
            env = start["environment"]
            calls.append(
                dict(
                    at=start["at"],
                    backend=env["SYMMETRIX_BACKEND"],
                    omp=env.get("OMP_NUM_THREADS"),
                    mkl=env.get("MKL_NUM_THREADS"),
                    affinity=" ".join(map(str, start.get("cpu_affinity", []))),
                )
            )
        if line.startswith('{"event": "ap_end"'):
            end = json.loads(line)
            calls[-1].update(
                {
                    k: end[k]
                    for k in ("finished_at", "elapsed_seconds", "cpu_seconds", "peak_rss_mb", "returncode", "reason")
                }
            )
    if not calls or any("finished_at" not in c for c in calls):
        raise ValueError(f"Missing AP boundary in {path}")
    return calls, steps, warnings


def validate_files(directory, entries):
    """Rehash input and RES artifacts and verify the scientific fields against the core."""
    for entry in entries:
        if entry.get("input_path"):
            checked(directory / entry["input_path"], entry["input_sha256"])
        if entry.get("result_path"):
            path = checked(directory / entry["result_path"], entry["result_sha256"])
            parsed = parse_res(path, entry["native_id"])
            if any(parsed[k] != entry[k] for k in parsed):
                raise ValueError(f"Record mismatch in {path}")
        elif entry["converged"]:
            raise ValueError("Missing result for a converged candidate")


def historical(inputs):
    """Recover the exact AP timings of the original experiment without modifying it."""
    source = Path(inputs["source"])
    output = Path(read(source / "run.json")["spec"]["output_dir"]) / "Si"
    entries = inputs["original"]
    validate_files(output, entries)
    calls, steps, _ = parse_log(next(output.rglob("ap.log")))
    for entry, call, count in zip(entries, calls, steps, strict=True):
        call.update(
            attempt=entry["attempt"],
            atoms=entry["atom_count"],
            steps=count,
            committed_at=entry["committed_at"],
            enthalpy_ev=entry["energy_ev"],
            input_sha256=entry["input_sha256"],
            result_sha256=entry["result_sha256"],
        )
    if not math.isclose(sum(c["elapsed_seconds"] for c in calls), inputs["progress"]["ap_seconds"], abs_tol=1e-5):
        raise ValueError("AP ledger disagrees with original progress")
    return calls


def original_timeline(source, first):
    """Collect optional filesystem evidence, explicitly distinct from instrumented timings."""
    start = datetime.fromisoformat(first["at"]).timestamp()
    end = datetime.fromisoformat(first["finished_at"]).timestamp()
    models = [
        p.stat().st_mtime - start
        for p in (source / ".cache/models").glob("*.json")
        if start <= p.stat().st_mtime <= end
    ]
    artifacts = []
    spec = read(source / "run.json")["spec"]
    log = next((Path(spec["output_dir"]) / "Si").rglob("ap.log"))
    with log.open() as stream:
        env = json.loads(next(line for line in stream if line.startswith('{"event": "ap_start"')))["environment"]
    location = Path(env["SYMMETRIX_JIT_CACHE"]) / "artifacts"
    if location.exists() and (location.resolve() != location or location.stat().st_uid != os.getuid()):
        raise ValueError("Untrusted historical JIT cache")
    for manifest in location.glob("*/manifest.json"):
        if not start <= manifest.stat().st_mtime <= end:
            continue
        meta = read(manifest)
        fields = {"artifact": meta["artifact"], "sha256": meta["artifact_sha256"], "key": meta["cache_key"]}
        for key in ("source", "artifact"):
            filename = meta[key]
            if Path(filename).name != filename:
                raise ValueError("Invalid cache manifest filename")
            file = checked(manifest.parent / filename, meta[key + "_sha256"])
            fields[key + "_offset_s"] = file.stat().st_mtime - start
        artifacts.append(fields)
    timelines = source.parent.parent / ".matcsg" / source.name / "resources"
    cpu = []
    for path in timelines.rglob("timeline.jsonl"):
        for row in map(json.loads, path.read_text().splitlines()):
            if start <= row["time"] and row["time"] + row["dt"] <= end:
                cpu.append(dict(offset_s=row["time"] - start, seconds=row["dt"], cores=row["cpu"]))
    return dict(model_mtime_offsets_s=models, jit=artifacts, cpu_intervals=cpu)


def merge_spans(rows, child_runs, elapsed):
    """Replace parent dispatch wall time by its residual plus the AP root exactly once.

    Both processes use the same node's monotonic clock. CPU clocks are
    process-local and never subtracted across process boundaries.
    """
    merged = [r.copy() for r in rows]
    dispatch = [r for r in merged if r["name"] == "dispatch"]
    for i, (parent, child) in enumerate(zip(dispatch, child_runs, strict=True), 1):
        (ap,) = [r for r in child["rows"] if r["name"] == "ap"]
        before = ap["start"] - parent["start"]
        after = parent["wall"] - before - ap["wall"]
        if min(before, after) < 0:
            raise ValueError("AP timing lies outside its worker interval")
        parent.update(call=i, before_ap=before, after_ap=after, own=before + after)
        merged.extend(dict(r, call=i) for r in child["rows"])
    remainder = elapsed - sum(r.get("own", 0.0) for r in merged)
    if remainder < -1e-5 or any(r.get("own", 0) < -1e-5 for r in merged):
        raise ValueError("Overlapping or negative exclusive time")
    return merged, remainder


def breakdown(rows):
    """Exclusive stage seconds. Iteration markers overlap and are diagnostic only."""
    totals = Counter()
    for r in rows:
        if r["name"] == "iteration":
            continue
        stage = "11_first" if r.get("parent") == "first" else STAGES[r["name"]]
        totals[stage] += r["own"]
    return {stage: totals[stage] for stage in sorted(set(STAGES.values()))}


def candidate_rows(key, entries, rows, steps, case, inputs):
    """Pair timings by native ID, never by dividing the AP duration by batch size."""
    traces = defaultdict(list)
    for r in rows:
        if r.get("native"):
            traces[r["native"]].append(r)
    for entry in entries:
        i = entry["attempt"] - 1
        native = entry["native_id"]
        if not case["search"] and inputs["hashes"][case["size"]][i % 10] != entry["input_sha256"]:
            raise ValueError(f"Wrong fixed structure {key}/{native}")
        item = dict(
            case=key,
            attempt=i + 1,
            native=native,
            atoms=entry.get("atom_count"),
            status=entry["status"],
            input_sha256=entry.get("input_sha256"),
            enthalpy_ev=entry.get("energy_ev"),
            steps=steps[i] if len(steps) == len(entries) and not case["search"] else None,
            committed_at=entry["committed_at"],
            result_sha256=entry.get("result_sha256"),
        )
        if case["profile"] and entry.get("result_path"):
            trace = traces[native]

            def times(name):
                return [r for r in trace if r["name"] == name]

            (cand,) = times("candidate")
            (fire,) = times("fire")
            (first,) = times("first")
            if len(times("iteration")) != fire["steps"] + 1:
                raise ValueError(f"Incomplete FIRE trace {key}/{native}")
            item.update(
                call=cand["call"],
                steps=fire["steps"],
                relax_s=cand["wall"],
                fire_s=fire["wall"],
                first_eval_s=first["wall"],
                evaluations=1 + len(times("evaluate")),
                eval_s=sum(r["wall"] for r in times("evaluate")),
                res_s=sum(r["wall"] for r in times("res")),
                cpu_s=cand["cpu"],
                model_hit=not times("extract"),
                init_s=sum(r["own"] for r in times("calculator")),
            )
        yield item


def verify_request(path, case, inputs):
    """Check the actual frozen request, independent of the launcher's requested settings."""
    manifest = read(path / "run/run.json")
    spec = manifest["spec"]
    target = dict(inputs["relaxation"], device=case["device"], omp_num_threads=case["omp"], mkl_num_threads=case["mkl"])
    expected = dict(
        relaxation=target,
        model_hashes={inputs["model"]: inputs["model_sha256"]},
        formulas=["Si"],
        generator="airss",
        mode="search" if case["search"] else "replay",
        num_structures=case["count"],
        chunk_size=case["chunk"],
        candidate_timeout=600,
        max_running_time=case["limit"],
    )
    for field, value in expected.items():
        if spec[field] != value:
            raise ValueError(f"{path.name} unexpected {field}")
    if case["search"]:
        checked(path / "run/inputs/seed.cell", inputs["seed"])
    else:
        order = [source["sha256"] for source in spec["libraries"]["Si"]]
        if order != inputs["hashes"][case["size"]] * (10 if case["count"] == 100 else 1):
            raise ValueError(f"{path.name} unexpected input order")
    return manifest


def _source_version(manifest):
    """Report the recorded software version without rewriting archived measurements."""
    software = manifest["software"]
    return software["matcsg_source"] if "matcsg_source" in software else software["cryoxplorer_source"]


def summarize(path, inputs, stream):
    """Check a completed benchmark run and retain cold, steady and direct timings separately."""
    case = read(path / "case.json")
    worker = read(path / "worker.json")
    timing = read(path / "timing.json")
    progress = worker["progress"]
    key = f"{path.parent.name}/{path.name}"
    manifest = verify_request(path, case, inputs)
    entries = sorted([read(p) for p in (path / "run/Si/records").glob("a*.json")], key=lambda x: x["attempt"])
    validate_files(path / "output/Si", entries)
    calls, steps, warnings = parse_log(next((path / "output").rglob("ap.log")))
    if len(entries) != progress["attempted"] or sum(e["converged"] for e in entries) != progress["converged"]:
        raise ValueError(f"{key} count mismatch. Check records and shared filesystem visibility before retrying.")
    if any((c["backend"] == "cpu") != (case["device"] == "cpu") for c in calls):
        raise ValueError(f"{key} device mismatch")
    for call in calls:
        if (int(call["omp"]), int(call["mkl"])) != (case["omp"], case["mkl"]):
            raise ValueError(f"{key} actual threads differ from request")
        if len(call["affinity"].split()) != case["omp"]:
            raise ValueError(f"{key} unexpected affinity")
    completed = progress["status"] == "DONE"
    # A sustained run ends at either 100 attempts or the scheduled 600 s.
    capped = (
        case.get("group") == "E"
        and case["limit"] == 600
        and progress["reason"] == "time_budget"
        and progress["attempted"] > 0
    )
    if not completed and not capped:
        case["group"] += "-partial"
    traced = case["profile"]
    traces = []
    if traced and (path / "ap.jsonl").exists():
        traces = [json.loads(s) for s in (path / "ap.jsonl").read_text().splitlines()]
    if traced and len(calls) != len(traces):
        if completed:
            raise ValueError(f"Incomplete AP trace {key}")
        # The last AP may have been stopped before its process-local trace
        # flushed. Preserve worker boundaries, without claiming a breakdown.
        traced = False
        traces = []
    if case["profile"] and not traced:
        rows = worker["rows"]
        residual = timing["elapsed"] - sum(r["own"] for r in rows)
    else:
        rows, residual = merge_spans(worker["rows"], traces, timing["elapsed"])
    for row in rows:
        stream.write(json.dumps(dict(case=key, **row), separators=(",", ":")) + "\n")
    for n, call in enumerate(calls, 1):
        stream.write(json.dumps(dict(case=key, name="ap_log", call=n, **call), separators=(",", ":")) + "\n")
    if timing["vram_mib"]:
        stream.write(
            json.dumps(dict(case=key, name="vram_mib", samples=timing["vram_mib"]), separators=(",", ":")) + "\n"
        )
    candidates = list(candidate_rows(key, entries, rows, steps, dict(case, profile=traced), inputs))
    samples = {k: v for t in traces for k, v in t["samples"].items()}
    if traced and any(e.get("result_path") and e["native_id"] not in samples for e in entries):
        raise ValueError(f"{key} missing endpoint samples")
    wall = progress["wall_seconds"]
    count = len(entries)
    done = progress["converged"]
    (worker_row,) = [r for r in rows if r["name"] == "worker"]
    result: dict = dict(
        case=key,
        **case,
        run_status=progress["status"],
        trace_complete=traced if case["profile"] else None,
        source_version=_source_version(manifest),
        attempted=count,
        converged=done,
        failed=progress["failed"],
        convergence_pct=100 * done / count if count else None,
        failure_pct=100 * progress["failed"] / count if count else None,
        reason=progress["reason"],
        elapsed_s=timing["elapsed"],
        loop_s=wall,
        ap_s=progress["ap_seconds"],
        calls=len(calls),
        fire_steps=sum(steps),
        seconds_per_attempt=wall / count if count else None,
        converged_per_hour=done * 3600 / wall,
        ap_cpu_s=sum(c["cpu_seconds"] for c in calls),
        core_s_per_attempt=(worker_row["cpu"] + sum(c["cpu_seconds"] for c in calls)) / count if count else None,
        per_bound_core_hour=done * 3600 / (wall * case["omp"]),
        rss_gib=max(c["peak_rss_mb"] for c in calls) / 1024,
        vram_gib=max((v / 1024 for _, v in timing["vram_mib"]), default=None),
        kokkos_errors=warnings,
        worker_boot_exit_s=residual,
        first_ap_s=calls[0]["elapsed_seconds"],
        last_ap_s=calls[-1]["elapsed_seconds"],
        mean_later_ap_s=statistics.mean(c["elapsed_seconds"] for c in calls[1:]) if len(calls) > 1 else None,
        last_rss_gib=calls[-1]["peak_rss_mb"] / 1024,
        first_rss_gib=calls[0]["peak_rss_mb"] / 1024,
        first_commit_s=(
            datetime.fromisoformat(entries[0]["committed_at"]) - datetime.fromisoformat(calls[0]["at"])
        ).total_seconds()
        if count
        else None,
    )
    if traced:
        result.update(breakdown(rows))
        ends = [r["start"] + r["wall"] for r in rows if r["name"] == "res"]
        result["first_res_s"] = min(ends) - timing["start"] if ends else None
        for event in ("neighbors", "mace", "collect", "trajectory"):
            matching = [r["own"] for r in rows if r["name"] == event and r.get("parent") != "first"]
            result[event + "_s"] = sum(matching) if matching else None
        result["ap_entry_s"] = sum(r.get("before_ap", 0.0) for r in rows)
        result["ap_exit_s"] = sum(r.get("after_ap", 0.0) for r in rows)
        result["model_inclusive_s"] = sum(r["wall"] for r in rows if r["name"] == "model")
        evaluations = [r["wall"] for r in rows if r["name"] == "evaluate"]
        measured = [r["wall"] for r in rows if r["name"] == "candidate"]
        result.update(
            jit_built=sum(r.get("status") == "built" for r in rows),
            jit_hit=sum(r.get("status") == "cached" for r in rows),
            jit_fallback=sum(r.get("status") == "fallback" for r in rows),
            conversions=sum(r["name"] == "extract" for r in rows),
            calculators=sum(r["name"] == "calculator" for r in rows),
            precision=",".join(sorted({r["precision"] for r in rows if "precision" in r})),
            evaluations=len(evaluations),
            eval_ms=1000 * statistics.mean(evaluations) if evaluations else None,
            first_relax_s=measured[0] if measured else None,
            subsequent_mean_s=statistics.mean(measured[1:]) if len(measured) > 1 else None,
        )
    return result, candidates, samples


def compare(left, right, natoms):
    """Return absolute endpoint errors in eV/atom, eV/Å and eV/Å³."""
    result = {}
    for point in ("initial", "final"):
        for field, unit, divisor in (("energy", "ev_atom", natoms), ("forces", "ev_a", 1), ("stress", "ev_a3", 1)):
            a, b = (np.asarray(s[point][field], dtype=float) for s in (left, right))
            if a.shape != b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
                raise ValueError(f"Invalid {point} {field}")
            result[f"{point}_{field}_{unit}"] = float(np.max(np.abs(a - b))) / divisor
    return result


def validation(data, inputs):
    """Match only identical input hashes. Determine same-device noise before CPU/GPU checks."""
    rows = []
    refs = {}
    for run, cands, samples in data:
        if run["search"] or not run["profile"]:
            continue
        for c in cands:
            if c["native"] in samples:
                key = (run["device"], c["input_sha256"])
                if key not in refs or run["group"] in ("C1", "D"):
                    refs[key] = (run["case"], c, samples[c["native"]])
    for run, cands, samples in data:
        if run["search"]:
            continue
        for c in cands:
            sha = c["input_sha256"]
            target = samples.get(c["native"])
            pairs = []
            if sha in inputs["hashes"]["small"]:
                record = inputs["original"][inputs["hashes"]["small"].index(sha)]
                pairs.append(
                    ("original", "original", dict(status=record["status"], enthalpy_ev=record["energy_ev"]), None)
                )
            for device in ("cpu", "cuda"):
                if (device, sha) not in refs:
                    continue
                case, ref, sample = refs[device, sha]
                if case != run["case"]:
                    pairs.append(("repeat" if run["device"] == device else "cross", case, ref, sample))
            for kind, reference, ref, sample in pairs:
                row = dict(
                    kind=kind,
                    case=run["case"],
                    attempt=c["attempt"],
                    reference=reference,
                    input_sha256=sha,
                    status_equal=c["status"] == ref["status"],
                )
                if c["enthalpy_ev"] is not None and ref["enthalpy_ev"] is not None:
                    row["enthalpy_ev_atom"] = abs(c["enthalpy_ev"] - ref["enthalpy_ev"]) / c["atoms"]
                if sample and target:
                    row.update(compare(sample, target, c["atoms"]))
                rows.append(row)
    # Numerical review flags, not a physical convergence criterion. The RES
    # title stores six digits after the decimal point for the entire cell.
    noise = defaultdict(float)
    by_case = {r["case"]: r for r, _, _ in data}
    for row in rows:
        if row["kind"] == "repeat" and row["status_equal"] and by_case[row["case"]].get("omp") == 1:
            for k, v in row.items():
                if isinstance(v, float):
                    noise[k] = max(v, noise[k])
    for row in rows:
        flags = []
        if not row["status_equal"]:
            flags.append("status")
        if "enthalpy_ev_atom" not in row:
            flags.append("missing_enthalpy")
        for k, v in row.items():
            if isinstance(v, float) and v > max(noise[k], 1e-6 if k == "enthalpy_ev_atom" else 1e-10):
                flags.append(k)
        row["review"] = ",".join(flags)
    return rows, dict(noise)


def accounting(ids):
    """Account for full allocations including the CPUs of GPU jobs; exclude queue time."""
    command = shutil.which("sacct")
    if not command or not ids or not all(j.isdecimal() for j in ids):
        raise ValueError("Slurm accounting requires sacct and numeric job IDs")
    fields = (
        "JobID,Partition,NodeList,Submit,Eligible,Start,End,ElapsedRaw,AllocCPUS,AllocTRES,State,ExitCode,Timelimit"
    )
    output = subprocess.run(
        [command, "-XP", "-j", ",".join(ids), "-o", fields], capture_output=True, text=True, check=True
    ).stdout
    rows: list[dict] = list(csv.DictReader(output.splitlines(), delimiter="|"))
    if sorted(r["JobID"] for r in rows) != sorted(ids):
        raise ValueError("Incomplete Slurm accounting")
    for row in rows:
        row["queue_s"] = (datetime.fromisoformat(row["Start"]) - datetime.fromisoformat(row["Submit"])).total_seconds()
        if row.get("Eligible") and row["Eligible"] != "Unknown":
            row["eligible_wait_s"] = (
                datetime.fromisoformat(row["Start"]) - datetime.fromisoformat(row["Eligible"])
            ).total_seconds()
        gpu = re.search(r"(?:^|,)gres/gpu=(\d+)", row["AllocTRES"])
        hours = int(row["ElapsedRaw"]) / 3600
        row["cpu_core_hours"] = int(row["AllocCPUS"]) * hours
        row["gpu_hours"] = int(gpu.group(1)) * hours if gpu else 0.0
    if sum(r["cpu_core_hours"] for r in rows) > 16 or sum(r["gpu_hours"] for r in rows) > 2:
        raise ValueError("Allocation budget exceeded")
    return rows


def distributions(results, output):
    """Summarize comparable samples, including variability within sustained runs."""
    samples = defaultdict(list)
    for r in results:
        if r["group"].startswith("A4"):
            samples[(r["device"] + "/A4", "loop_s")].append(r["loop_s"])
        elif r["group"].startswith("DR"):
            samples[(r["device"] + "/DR/" + r["size"], "loop_s")].append(r["loop_s"])
    with (output / "stages.jsonl").open() as stream:
        for span in map(json.loads, stream):
            name = span["name"]
            if name in {"candidate", "evaluate", "iteration", "first"}:
                samples[(span["case"], name + "_s")].append(span["wall"])
            if name == "ap_log":
                samples[(span["case"], "ap_s")].append(span["elapsed_seconds"])
    rows = []
    for (case, metric), values in sorted(samples.items()):
        rows.append(
            dict(
                case=case,
                metric=metric,
                n=len(values),
                mean=statistics.mean(values),
                median=statistics.median(values),
                min=min(values),
                max=max(values),
                p95=np.percentile(values, 95) if len(values) >= 20 else None,
            )
        )
    csv_table(output / "statistics.csv", rows)
    return samples


def comparisons(results, samples, output):
    """Compare matched fixed inputs; project only from completed, unprofiled E runs."""
    plain = {
        (r.get("partition"), r["case"].split("/")[-1]): r
        for r in results
        if not r["profile"] and not r["search"] and not r["group"].endswith("-partial")
    }
    overhead = []
    estimates = []
    for r in results:
        if r["group"].endswith("-partial"):
            continue
        key = r["case"].removesuffix("-trace") + "-plain"
        ref = plain.get((r.get("partition"), key.split("/")[-1]))
        if r["profile"] and ref:
            overhead.append(
                dict(
                    case=r["case"],
                    baseline=ref["case"],
                    trace_s=r["loop_s"],
                    plain_s=ref["loop_s"],
                    difference_pct=100 * (r["loop_s"] / ref["loop_s"] - 1),
                    steps_equal=r["fire_steps"] == ref["fire_steps"],
                    counts_equal=r["converged"] == ref["converged"],
                )
            )
        if r["group"] != "E" or r["profile"] or not r["attempted"]:
            continue
        device = r["device"]
        ap = samples[(r["case"], "ap_s")]
        observed = r["attempted"]
        overhead_s = (r["loop_s"] - sum(ap)) / observed
        # The final batch may be cut short. Only complete batches describe
        # the observed range, but charge *all* time to the point estimate.
        complete_ap = ap[: observed // r["chunk"]]
        hot = statistics.median(samples[(device + "/A4", "loop_s")])
        (cold,) = [a["loop_s"] for a in results if a["group"] == "A1" and a["device"] == device]
        for n in (100, 1000, 10000):
            seconds = n * r["loop_s"] / observed
            estimates.append(
                dict(
                    case=r["case"],
                    attempts=n,
                    hot_s=seconds,
                    cold_s=seconds + cold - hot,
                    fast_batch_s=n * (min(complete_ap) / r["chunk"] + overhead_s) if complete_ap else None,
                    slow_batch_s=n * (max(complete_ap) / r["chunk"] + overhead_s) if complete_ap else None,
                )
            )
    csv_table(output / "overhead.csv", overhead)
    if estimates:
        csv_table(output / "estimates.csv", estimates)


def _export_data(root, output):
    """Create shareable evidence from a private benchmark tree and the original run."""
    inputs = read(root / "inputs.json")
    checked(Path(inputs["model"]), inputs["model_sha256"])
    checked(root / "seed.cell", inputs["seed"])
    output.mkdir(parents=True, exist_ok=True)
    calls = historical(inputs)
    csv_table(output / "original.csv", calls)
    timeline = original_timeline(Path(inputs["source"]), calls[0])
    (output / "original-timeline.json").write_text(json.dumps(timeline, indent=2) + "\n")
    env = {p.parent.name: read(p) for p in sorted(root.glob("*/environment.json"))}
    for name, job in env.items():
        manifests = (root / name).glob("*/run/run.json")
        job["matcsg_source"] = sorted({_source_version(read(p)) for p in manifests})
        if job["cuda_visible"] is None:
            job["gpu"] = None
    (output / "environment.json").write_text(json.dumps(env, indent=2) + "\n")
    csv_table(output / "slurm-accounting.csv", accounting([e["job"] for e in env.values()]))
    with (output / "stages.jsonl").open("w") as f:
        data = [
            summarize(p.parent, inputs, f)
            for p in sorted(root.glob("*/*/timing.json"))
            if (p.parent / "worker.json").exists()
        ]
    validation_rows, noise = validation(data, inputs)
    summary = {k: inputs[k] for k in ("hashes", "seed", "model_sha256", "progress", "software", "rng")}
    summary.update(
        source=Path(inputs["source"]).name,
        model=Path(inputs["model"]).name,
        relaxation={k: v for k, v in inputs["relaxation"].items() if k != "calculator"},
        repeat_maxima=noise,
        settings={r["case"]: read(root / r["case"] / "case.json") for r, _, _ in data},
    )
    (output / "configurations.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    csv_table(output / "results.csv", [r for r, _, _ in data])
    csv_table(output / "candidates.csv", [c for _, items, _ in data for c in items])
    csv_table(output / "validation.csv", validation_rows)
    with (output / "endpoints.jsonl").open("w") as f:
        for r, _, samples in data:
            for native, sample in samples.items():
                f.write(
                    json.dumps(dict(case=r["case"], native=native, **sample), separators=(",", ":"), allow_nan=False)
                    + "\n"
                )
    results = [r for r, _, _ in data]
    comparisons(results, distributions(results, output), output)
    return results


def export(root, output, *, plots=False):
    """Publish only after all checks pass, even when shared storage is briefly stale."""
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as staging:
        temporary = Path(staging)
        results = _export_data(root, temporary)
        if plots:
            from scripts.compute_figures import figures

            figures(results, temporary)
        for path in temporary.rglob("*"):
            if path.is_file():
                target = output / path.relative_to(temporary)
                target.parent.mkdir(exist_ok=True, parents=True)
                path.replace(target)
        return results


def main():
    """Run from the repository root after the benchmark jobs return."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--figures", action="store_true")
    args = parser.parse_args()
    results = export(args.root, args.output, plots=args.figures)
    print(f"Validated {len(results)} runs and {sum(r['attempted'] for r in results)} attempts")


if __name__ == "__main__":
    main()
