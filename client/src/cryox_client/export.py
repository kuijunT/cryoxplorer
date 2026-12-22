"""Create portable result archives from freshly verified records without modifying a run."""

import base64
import csv
import io
import json
import re
import tempfile
from contextlib import closing
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from cryox_client.cache import normalized_candidate
from cryox_client.workbench import Workbench, pick

FIELDS = ("task", "composition", "candidate", "attempt", "status", "atoms", "enthalpy", "committed", "checksum")


def _csv_value(value):
    """Prevent spreadsheet formulas in text imported from a historical manifest."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _file_stem(row, number, grouped, task_run):
    """Build portable relative ZIP paths from verified, single-component identities."""
    prefix = "structures"
    if grouped:
        task, composition = row["task"], row["composition"]
        for part in (task, composition):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.()-]*", part) or part.endswith("."):
                raise ValueError("Invalid task or composition in grouped archive")
        prefix += f"/{task}"
        if task_run or composition != task:
            prefix += f"/{composition}"
    return f"{prefix}/{number:06d}"


def archive(workbench: Workbench, uid: str, options):
    """Stage a complete ZIP before responding, so a failed hash check never yields a partial download."""
    from itertools import batched

    entry = workbench.index.entry(uid)
    environment = entry["environment"]
    task_run = bool(entry.get("task_run"))
    if entry["incomplete"]:
        raise ValueError("Index incomplete. Refresh before exporting.")
    if environment == "demo" and set(options.formats) != {"csv"}:
        raise ValueError("Only labelled example CSV can be exported in the demo")
    batch_id = uuid4().hex
    target = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024, mode="w+b")
    try:
        with (
            ZipFile(target, "w", ZIP_DEFLATED) as bundle,
            io.StringIO(newline="") as table,
            closing(workbench.index.export_rows(uid, options)) as selection,
        ):
            writer = csv.writer(table)
            writer.writerow(
                ["source", "run_id", "file_stem", *("enthalpy_eV_per_atom" if k == "enthalpy" else k for k in FIELDS)]
            )
            count = 0
            for page in batched(selection, 24):
                if environment == "demo":
                    verified = [{"row": row, "files": {}} for row in page]
                else:
                    verified = workbench.call(
                        environment,
                        "export",
                        {
                            "id": uid,
                            "request_id": batch_id,
                            "formats": options.formats,
                            "items": [pick(r) for r in page],
                        },
                    )
                for expected, item in zip(page, verified, strict=True):
                    row = normalized_candidate(item["row"], task_run)
                    if any(expected[field] != row[field] for field in FIELDS):
                        raise ValueError("Stale index. Rebuild the index before export.")
                    count += 1
                    stem = _file_stem(row, count, options.layout == "grouped", task_run)
                    for suffix, data in item["files"].items():
                        if suffix not in {"cell", "res", "cif"}:
                            raise ValueError("Unexpected structure file type")
                        bundle.writestr(f"{stem}.{suffix}", base64.b64decode(data, validate=True))
                    writer.writerow(
                        [
                            "DEMO" if environment == "demo" else "CryoXplorer",
                            _csv_value(entry["run_id"]),
                            stem,
                            *(_csv_value(row[field]) for field in FIELDS),
                        ]
                    )
            if count == 0:
                raise ValueError("No matching candidates for export")
            provenance = {
                k: entry.get(k)
                for k in (
                    "id",
                    "run_id",
                    "config_hash",
                    "software",
                    "mode",
                    "generator",
                    "backend",
                    "model_hashes",
                    "pressure",
                )
            }
            if entry.get("mode") == "replay":
                settings = entry.get("settings") or {}
                provenance.update(
                    generator=None, source_experiment=settings.get("replay"), source_stage=settings.get("stage")
                )
            provenance.update(
                count=count,
                layout=options.layout,
                request=batch_id,
                pressure_unit="GPa",
                enthalpy_unit="eV/atom",
                formats=options.formats,
                selection="manual" if options.ids else options.view,
                top_n=options.top_n if not options.ids and options.view == "ranked" else None,
                window_mev_per_atom=options.window if not options.ids and options.view == "ranked" else None,
            )
            bundle.writestr("provenance.json", json.dumps(provenance, indent=2))
            bundle.writestr(
                "DEMO.csv" if environment == "demo" else "candidates.csv", table.getvalue().encode("utf-8-sig")
            )
        target.seek(0)
        return target
    except BaseException:
        target.close()
        raise
