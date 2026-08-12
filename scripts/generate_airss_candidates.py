from __future__ import annotations

import argparse
import csv
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from pymatgen.core import Composition, Structure

REQUIRED_COLUMNS = {"formula", "cif_string"}
SYSTEM_MANIFEST_COLUMNS = (
    "dataset",
    "difficulty",
    "system_id",
    "material_id",
    "formula",
    "source",
    "reference_cif",
    "candidate_count",
    "status",
    "error",
)
CANDIDATE_MANIFEST_COLUMNS = (
    "dataset",
    "difficulty",
    "system_id",
    "material_id",
    "formula",
    "source",
    "reference_cif",
    "candidate_id",
    "structure_hash",
    "candidate_cell",
    "original_cell",
)


@dataclass(frozen=True)
class InputRecord:
    difficulty: str
    system_id: str
    material_id: str
    formula: str
    cif_string: str
    source: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract reference CIF files from benchmark CSVs and generate AIRSS candidates with ap."
    )
    parser.add_argument("csv_files", nargs="+", type=Path, help="CSV files containing formula and cif_string columns.")
    parser.add_argument("--dataset", required=True, help="Stable dataset name used in output paths and manifests.")
    parser.add_argument(
        "--seed", type=Path, default=Path("benchmark.cell"), help="AIRSS seed file. Default: benchmark.cell"
    )
    parser.add_argument("--n-per-system", type=int, default=10, help="Target candidate count per system. Default: 10")
    parser.add_argument("--limit", type=int, help="Only process the first N unique systems (useful for smoke tests).")
    parser.add_argument("--ap", dest="ap_executable", default="ap", help="ap executable name or path. Default: ap")
    parser.add_argument("--references-dir", type=Path, default=Path("data/references"))
    parser.add_argument("--candidates-dir", type=Path, default=Path("data/candidates"))
    parser.add_argument("--manifests-dir", type=Path, default=Path("data/manifests"))
    parser.add_argument(
        "--volume-minsep-source",
        choices=("none", "reference"),
        default="none",
        help="Use only the seed parameters, or estimate generation parameters from the reference CIF. Default: none",
    )
    parser.add_argument("--fail-fast", action="store_true", help="Stop immediately when one system fails.")
    parser.add_argument(
        "--dry-run", action="store_true", help="Write references and print ap commands without running ap."
    )
    return parser.parse_args()


def safe_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip()).strip("._-")
    if not name:
        raise ValueError(f"Cannot derive a safe path component from {value!r}.")
    return name


def validate_formula_and_cif(formula: str, cif_string: str, location: str) -> None:
    try:
        expected = Composition(formula).reduced_composition
        actual = Structure.from_str(cif_string, fmt="cif").composition.reduced_composition
    except Exception as error:
        raise ValueError(f"Invalid formula or CIF at {location}: {error}") from error
    if expected != actual:
        raise ValueError(
            f"Formula/CIF mismatch at {location}: CSV={expected.reduced_formula}, CIF={actual.reduced_formula}"
        )


def read_records(csv_files: Sequence[Path], limit: int | None = None) -> list[InputRecord]:
    records: list[InputRecord] = []
    seen: dict[str, InputRecord] = {}
    for csv_path in csv_files:
        with csv_path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            missing = REQUIRED_COLUMNS - set(reader.fieldnames or ())
            if missing:
                raise ValueError(f"{csv_path} is missing required columns: {', '.join(sorted(missing))}")
            for row_number, row in enumerate(reader, start=2):
                formula = (row.get("formula") or "").strip()
                cif_string = row.get("cif_string") or ""
                material_id = (row.get("material_id") or f"{csv_path.stem}-{row_number - 1:06d}").strip()
                system_id = safe_name(material_id)
                source = (row.get("source") or "unknown").strip()
                difficulty = (row.get("difficulty") or csv_path.stem).strip()
                location = f"{csv_path}:{row_number}"
                if not formula or not cif_string.strip():
                    raise ValueError(f"Empty formula or cif_string at {location}.")
                validate_formula_and_cif(formula, cif_string, location)
                record = InputRecord(difficulty, system_id, material_id, formula, cif_string, source)
                previous = seen.get(system_id)
                if previous and previous != record:
                    raise ValueError(f"Conflicting duplicate system_id {system_id!r} at {location}.")
                if previous is None:
                    seen[system_id] = record
                    records.append(record)
                    if limit is not None and len(records) >= limit:
                        return records
    return records


def write_reference(record: InputRecord, reference_root: Path) -> Path:
    path = reference_root / f"{record.system_id}.cif"
    content = record.cif_string.rstrip() + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != content:
        raise FileExistsError(f"Reference already exists with different content: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(content, encoding="utf-8")
    return path.resolve()


def candidate_files(candidate_dir: Path, seed_name: str) -> list[Path]:
    return sorted(path for path in candidate_dir.glob(f"{seed_name}-*.cell") if not path.name.endswith("-orig.cell"))


def build_ap_command(
    ap_executable: str,
    seed_name: str,
    formula: str,
    count: int,
    reference_path: Path,
    volume_minsep_source: str,
) -> list[str]:
    command = [
        ap_executable,
        "run",
        "search",
        "--seed",
        seed_name,
        "--formula",
        formula,
        "--nmax",
        str(count),
        "--build-only",
        "--workdir",
        ".",
    ]
    if volume_minsep_source == "reference":
        command.extend(["--volume-minsep-source", "reference", "--reference-structure", str(reference_path)])
    return command


def run_ap(command: Sequence[str], workdir: Path) -> tuple[int, str]:
    print("$", " ".join(command), flush=True)
    result = subprocess.run(
        command, cwd=workdir, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False
    )
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    return result.returncode, (result.stdout or "").strip()


def normalized_cell_hash(path: Path) -> str:
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            lines.append(" ".join(stripped.split()))
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def display_path(path: Path, project_root: Path) -> str:
    try:
        return str(path.resolve().relative_to(project_root))
    except ValueError:
        return str(path.resolve())


def collect_candidate_rows(
    record: InputRecord,
    dataset: str,
    reference_path: Path,
    candidate_dir: Path,
    seed_name: str,
    project_root: Path,
) -> list[dict[str, str]]:
    rows = []
    for path in candidate_files(candidate_dir, seed_name):
        structure_hash = normalized_cell_hash(path)
        candidate_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        original = path.with_name(f"{path.stem}-orig.cell")
        rows.append(
            {
                "dataset": dataset,
                "difficulty": record.difficulty,
                "system_id": record.system_id,
                "material_id": record.material_id,
                "formula": record.formula,
                "source": record.source,
                "reference_cif": display_path(reference_path, project_root),
                "candidate_id": f"{record.system_id}-{candidate_hash[:16]}",
                "structure_hash": structure_hash,
                "candidate_cell": display_path(path, project_root),
                "original_cell": display_path(original, project_root) if original.exists() else "",
            }
        )
    return rows


def write_manifest(path: Path, columns: Sequence[str], rows: Sequence[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", dir=path.parent, delete=False) as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        temporary_path = Path(handle.name)
    temporary_path.replace(path)


def validate_options(args: argparse.Namespace) -> tuple[Path, str, str]:
    if args.n_per_system < 1:
        raise ValueError("--n-per-system must be at least 1.")
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit must be at least 1.")
    seed_path = args.seed.resolve()
    if seed_path.suffix != ".cell" or not seed_path.is_file():
        raise FileNotFoundError(f"AIRSS seed file not found or not a .cell file: {seed_path}")
    ap_executable = shutil.which(args.ap_executable)
    if not ap_executable:
        raise FileNotFoundError(f"Cannot find ap executable: {args.ap_executable}")
    return seed_path, safe_name(args.dataset), ap_executable


def main() -> int:
    args = parse_args()
    try:
        seed_path, dataset, ap_executable = validate_options(args)
        records = read_records(args.csv_files, limit=args.limit)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    project_root = Path.cwd().resolve()
    reference_root = args.references_dir.resolve() / dataset
    candidate_root = args.candidates_dir.resolve() / dataset
    manifests_root = args.manifests_dir.resolve()
    system_rows: list[dict[str, object]] = []
    all_candidate_rows: list[dict[str, str]] = []

    for index, record in enumerate(records, start=1):
        print(f"[{index}/{len(records)}] {record.material_id} ({record.formula})", flush=True)
        status, error_message = "COMPLETE", ""
        reference_path = reference_root / f"{record.system_id}.cif"
        candidate_dir = candidate_root / record.system_id
        try:
            reference_path = write_reference(record, reference_root)
            candidate_dir.mkdir(parents=True, exist_ok=True)
            staged_seed = candidate_dir / seed_path.name
            if not staged_seed.exists() or staged_seed.read_bytes() != seed_path.read_bytes():
                shutil.copy2(seed_path, staged_seed)
            existing_count = len(candidate_files(candidate_dir, seed_path.stem))
            missing_count = max(0, args.n_per_system - existing_count)
            if missing_count and not args.dry_run:
                command = build_ap_command(
                    ap_executable,
                    seed_path.stem,
                    record.formula,
                    missing_count,
                    reference_path,
                    args.volume_minsep_source,
                )
                returncode, output = run_ap(command, candidate_dir)
                if returncode:
                    raise RuntimeError(output or f"ap exited with status {returncode}")
            elif missing_count:
                command = build_ap_command(
                    ap_executable,
                    seed_path.stem,
                    record.formula,
                    missing_count,
                    reference_path,
                    args.volume_minsep_source,
                )
                print("DRY RUN: $", " ".join(command))
            candidate_rows = collect_candidate_rows(
                record, dataset, reference_path, candidate_dir, seed_path.stem, project_root
            )
            all_candidate_rows.extend(candidate_rows)
            if args.dry_run and len(candidate_rows) < args.n_per_system:
                status = "DRY_RUN"
            elif len(candidate_rows) < args.n_per_system:
                status = "PARTIAL"
                error_message = f"Expected {args.n_per_system} candidates, found {len(candidate_rows)}."
        except Exception as error:
            status, error_message = "FAILED", str(error)
            candidate_rows = collect_candidate_rows(
                record, dataset, reference_path, candidate_dir, seed_path.stem, project_root
            )
            all_candidate_rows.extend(candidate_rows)
            print(f"FAILED: {error}", file=sys.stderr)
            if args.fail_fast:
                system_rows.append(
                    system_manifest_row(
                        record, dataset, reference_path, len(candidate_rows), status, error_message, project_root
                    )
                )
                break
        system_rows.append(system_manifest_row(
            record, dataset, reference_path, len(candidate_rows), status, error_message, project_root
        ))

    system_manifest = manifests_root / f"{dataset}_systems.csv"
    candidate_manifest = manifests_root / f"{dataset}_candidates.csv"
    write_manifest(system_manifest, SYSTEM_MANIFEST_COLUMNS, system_rows)
    write_manifest(candidate_manifest, CANDIDATE_MANIFEST_COLUMNS, all_candidate_rows)
    print(f"System manifest: {display_path(system_manifest, project_root)}")
    print(f"Candidate manifest: {display_path(candidate_manifest, project_root)}")
    return 1 if any(row["status"] in {"FAILED", "PARTIAL"} for row in system_rows) else 0


def system_manifest_row(
    record: InputRecord,
    dataset: str,
    reference_path: Path,
    candidate_count: int,
    status: str,
    error: str,
    project_root: Path,
) -> dict[str, object]:
    return {
        "dataset": dataset,
        "difficulty": record.difficulty,
        "system_id": record.system_id,
        "material_id": record.material_id,
        "formula": record.formula,
        "source": record.source,
        "reference_cif": display_path(reference_path, project_root),
        "candidate_count": candidate_count,
        "status": status,
        "error": error,
    }


if __name__ == "__main__":
    raise SystemExit(main())
