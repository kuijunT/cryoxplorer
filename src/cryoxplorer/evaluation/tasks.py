"""Composition-scoped evaluation of committed task candidates using the existing matcher."""

import csv
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from pymatgen.core import Composition

from cryoxplorer.evaluation.matching import StructureMatch, StructureMatchConfig, _evaluate_candidate, load_structure
from cryoxplorer.records import artifact_path, candidate_records, read_run


def match_task_run(csv_path, run, *, n=None, config=None, stage="relax", task_id=None, manifest=None):
    manifest = read_run(run) if manifest is None else manifest
    keys = list(manifest["spec"]["tasks"])
    if task_id is not None:
        if task_id not in keys:
            raise ValueError("Task ID is not in run")
        keys = [task_id]
    references = defaultdict(list)
    if csv_path is not None:
        path = Path(csv_path).expanduser().resolve()
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not {"formula", "reference_cif"}.issubset(reader.fieldnames or []):
                raise ValueError("References require formula,reference_cif columns")
            for row in reader:
                formula = Composition(row["formula"]).reduced_formula
                value = (row.get("reference_cif") or "").strip()
                if not value or value.casefold() in {"none", "null", "nan", "无"}:
                    continue
                reference = (path.parent / Path(value).expanduser()).resolve()
                if reference in references[formula]:
                    raise ValueError("Duplicate composition/reference")
                references[formula].append(reference)
    matcher = (config or StructureMatchConfig()).matcher()
    results = []
    stages = ("generation", "relax") if stage == "both" else (stage,)
    for key in keys:
        rows = candidate_records(run / key)
        for current in stages:
            eligible = rows
            if n is not None:
                groups = defaultdict(list)
                for row in rows:
                    if row["status"] == "CONVERGED":
                        groups[row["reduced_formula"]].append(row)
                eligible = [
                    row
                    for group in groups.values()
                    for row in sorted(
                        group, key=lambda item: (item["energy_ev"] / item["atom_count"], item["candidate_id"])
                    )[:n]
                ]
            for row in eligible:
                formula = row.get("reduced_formula", "")
                path_key = "input_path" if current == "generation" else "result_path"
                candidate = artifact_path(run / key, row[path_key]) if path_key in row else None
                applicable = references.get(formula, []) or [None]
                for reference in applicable:
                    result = StructureMatch(
                        formula,
                        row["candidate_id"],
                        reference,
                        candidate,
                        None,
                        None,
                        None,
                        stage=current,
                        relax_status=row["status"],
                        task_id=key,
                    )
                    if (
                        "input_path" not in row
                        or row.get("input_error")
                        or current == "relax"
                        and row["status"] != "CONVERGED"
                    ):
                        results.append(replace(result, evaluation="ineligible_status", reason=row.get("reason", "")))
                    elif reference is None:
                        results.append(
                            replace(result, evaluation="no_reference", reason="No applicable composition reference")
                        )
                    else:
                        try:
                            structure = load_structure(reference)
                            if structure.composition.reduced_composition != Composition(formula).reduced_composition:
                                raise ValueError("Reference composition disagrees with its declared formula")
                            results.append(_evaluate_candidate(result, structure, matcher))
                        except (OSError, ValueError, IndexError) as error:
                            results.append(replace(result, evaluation="reference_error", reason=str(error)))
            if not eligible:
                results.append(
                    StructureMatch(
                        "",
                        "",
                        None,
                        None,
                        None,
                        None,
                        None,
                        stage=current,
                        task_id=key,
                        evaluation="no_candidates",
                        reason="No eligible commits",
                    )
                )
    return results


def task_match_summary(results):
    """Count distinct candidates independently of reference multiplicity, grouped by task and stage."""
    groups = defaultdict(list)
    for result in results:
        groups[(result.task_id, result.stage)].append(result)
    output = []
    for (task_id, stage), group in sorted(groups.items()):
        candidates = {r.candidate_id for r in group if r.candidate_id}
        evaluated = {r.candidate_id for r in group if r.candidate_id and r.is_match is not None}
        matched = {r.candidate_id for r in group if r.candidate_id and r.is_match is True}
        no_reference = {r.candidate_id for r in group if r.evaluation == "no_reference"}
        output.append(
            {
                "task_id": task_id,
                "stage": stage,
                "candidate_count": len(candidates),
                "evaluated_count": len(evaluated),
                "match_count": len(matched),
                "no_reference_count": len(no_reference),
                "unevaluated_count": len(candidates - evaluated),
                "composition_count": len({r.formula for r in group if r.formula}),
            }
        )
    return output
