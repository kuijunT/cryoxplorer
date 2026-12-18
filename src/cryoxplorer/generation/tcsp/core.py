"""TCSP 2.0's validated normal-oxidation-state path, without relaxation or publication.

Adapted from MIT-licensed usccolumbia/TCSP main.py, utils.py and
find_similarformula/find_compositionX_new3.py, commit 428dc70cf1844252f2e950796c5e96819911dcad.
See LICENSE-TCSP.txt. The broken oxidation-state fallback is explicitly refused.
"""

import itertools
import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from pymatgen.core import Composition, Element, Structure
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

from cryoxplorer.generation.parameters import PROTOTYPE, validate_parameters
from cryoxplorer.generation.tcsp.bertos import BertosPredictor
from cryoxplorer.records import component, digest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TCSPResources:
    database: Path
    template_dir: Path
    embeddings: Path
    model_dir: Path
    tokenizer_dir: Path

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            object.__setattr__(self, name, Path(getattr(self, name)).expanduser().resolve())


def generate_full_anonymized_formula(formula):
    """Preserve original element order, full counts and int conversion; do not reduce."""
    comp = Composition(formula)
    element_map = {element: chr(65 + i) for i, element in enumerate(comp.as_dict())}
    return "".join(
        f"{element_map[element]}{int(count) if count != 1 else ''}" for element, count in comp.as_dict().items()
    )


def formula_euclidean_distance(formula1, formula2, embeddings):
    elements1 = sorted(Composition(formula1).elements, key=lambda e: (e.X, e.number))
    elements2 = sorted(Composition(formula2).elements, key=lambda e: (e.X, e.number))
    total_score, unmatched_pairs, group_diff = 0, 0, 0
    for element1, element2 in zip(elements1, elements2):
        if element1.symbol == element2.symbol:
            continue
        unmatched_pairs += 1
        if element1.symbol not in embeddings or element2.symbol not in embeddings:
            return 99999
        vector1, vector2 = embeddings[element1.symbol], embeddings[element2.symbol]
        total_score += math.sqrt(sum((a - b) ** 2 for a, b in zip(vector1, vector2)))
        if element1.group != element2.group:
            group_diff += 1
    return (total_score + group_diff) / unmatched_pairs if unmatched_pairs > 0 else 0


def pair_euclidean_distance(pairs, embeddings):
    total_score, group_diff = 0, 0
    for element1, element2 in pairs:
        vector1, vector2 = embeddings[element1], embeddings[element2]
        total_score += math.sqrt(sum((a - b) ** 2 for a, b in zip(vector1, vector2)))
        if Element(element1).group != Element(element2).group:
            group_diff += 1
    return (total_score + group_diff) / max(1, len(pairs))


def replacement_pairs(target_states, template_states):
    """Original normal-path permutations and (query, template) direction, without identity pairs."""
    target = sorted(target_states.items(), key=lambda item: item[1])
    template = sorted(template_states.items(), key=lambda item: item[1])
    if [state for _, state in target] != [state for _, state in template]:
        raise ValueError("Unsupported TCSP oxidation-state fallback: original has undefined elements/reversed mapping")
    if len(target) < 2:
        raise ValueError("Unsupported TCSP single-element replacement: original grouping is incomplete")
    # Same stable within-valence order and nested product order as utils.replacementPair.
    groups = [[symbol for symbol, _ in items] for _, items in itertools.groupby(template, key=lambda item: item[1])]
    solutions = []
    for grouped in itertools.product(*(itertools.permutations(group) for group in groups)):
        pattern = list(itertools.chain.from_iterable(grouped))
        pairs = [(item[0], symbol) for item, symbol in zip(target, pattern) if item[0] != symbol]
        if pairs:
            solutions.append(pairs)
    return solutions


def element_replace(structure: Structure, applied_pairs) -> Structure:
    """Apply the template-to-query mapping simultaneously, leaving the input geometry intact."""
    return structure.copy().replace_species(dict(applied_pairs))


def validate_candidate(structure, formula):
    if structure.composition.reduced_composition != Composition(formula).reduced_composition:
        raise ValueError(f"TCSP replacement produced {structure.composition}, expected {formula}")
    if (
        not structure.is_ordered
        or not np.isfinite(structure.lattice.matrix).all()
        or not np.isfinite(structure.frac_coords).all()
        or not math.isfinite(structure.volume)
        or structure.volume <= 0
        or not structure.is_valid(tol=0.5)
    ):
        raise ValueError("TCSP replacement produced an invalid/disordered/overlapping structure")


class TCSPGenerator:
    """Reusable, lazy local predictor. generate() returns Structures plus audit data, with no writes.

    A custom predictor callable may be supplied for disposable tests; default inference uses only
    the configured local checkpoint. An instance must not be shared concurrently between threads.
    """

    def __init__(self, resources: TCSPResources, *, predictor=None):
        self.resources = resources
        self.predictor = (
            predictor if predictor is not None else BertosPredictor(resources.model_dir, resources.tokenizer_dir)
        )
        self._resource_hashes = None

    def _hash_resources(self):
        resources = self.resources
        paths = [resources.database, resources.embeddings]
        for directory in (resources.model_dir, resources.tokenizer_dir):
            paths.extend(path for path in sorted(directory.iterdir()) if path.is_file())
        current = {str(path): digest(path) for path in paths}
        if self._resource_hashes is not None and current != self._resource_hashes:
            raise ValueError("TCSP resources changed; construct a new generator for different scientific inputs")
        return current

    def generate(
        self,
        formula: str,
        *,
        topn: int = 5,
        allow_oxidation_fallback: bool = True,
        target_space_group: int | None = None,
    ) -> dict:
        """Rank template formulas and optionally filter unrelaxed replacements by space group."""
        validate_parameters({"allow_oxidation_fallback": allow_oxidation_fallback}, PROTOTYPE)
        if target_space_group is not None:
            validate_parameters({"target_space_group": target_space_group}, PROTOTYPE)
        if isinstance(topn, bool) or not isinstance(topn, int) or topn < 1:
            raise ValueError("topn must be a positive integer (number of template formulas, not structures)")
        comp = Composition(formula)
        if any(amount <= 0 or amount != int(amount) for amount in comp.as_dict().values()):
            raise ValueError("TCSP requires positive integer atom counts; fractional stoichiometry is unsupported")
        resources = self.resources
        hashes = self._hash_resources()
        self._resource_hashes = hashes
        embeddings = json.loads(resources.embeddings.read_text())
        database = pd.read_csv(resources.database, dtype={"full_formula": str}).fillna("NaN")
        if database.columns[0] != "material_id" or not {"material_id", "full_formula", "source_database"}.issubset(
            database.columns
        ):
            raise ValueError("TCSP database requires material_id as first column, full_formula and source_database")
        anonymous = generate_full_anonymized_formula(formula)
        matching = database.loc[
            [generate_full_anonymized_formula(value) == anonymous for value in database["full_formula"]]
        ]
        if matching.empty:
            raise ValueError(f"No TCSP templates with original anonymous formula {anonymous}")
        scores = {}
        for template_formula in matching["full_formula"]:
            try:
                score = formula_euclidean_distance(formula, template_formula, embeddings)
            except Exception:
                score = 99999  # Original calc() ranks failed template distances last.
            scores[template_formula] = score
        ranked = [
            {"rank": i, "formula": name, "score": score}
            for i, (name, score) in enumerate(sorted(scores.items(), key=lambda item: item[1]), 1)
        ]
        predictions = []

        def guess(value):
            result = self.predictor(value)
            predictions.append({"call_order": len(predictions) + 1, "formula": value, "result": dict(result)})
            return result

        target_states = guess(formula)
        formulas = [row["formula"] for row in ranked[1:]]  # Preserve main.py's headerless-CSV first-row skip.
        valid = []
        for value in formulas:
            states = guess(value)
            if sorted(target_states.values()) == sorted(states.values()):
                valid.append(str(Composition(value)).replace(" ", ""))
        fallback_used = not valid
        if fallback_used and not allow_oxidation_fallback:
            raise ValueError(f"No oxidation-state match for {formula} and fallback is disabled")
        if fallback_used:
            valid = [str(Composition(value)).replace(" ", "") for value in formulas]
        selected = valid[: min(len(valid), topn)]
        selection = {
            "anonymous_formula": anonymous,
            "matching_template_rows": len(matching),
            "ranked_unique_formulas": len(ranked),
            "skipped_first_row": ranked[:1],
            "formulas_after_original_first_row_skip": formulas,
            "valid_candidates_in_original_order": valid,
            "top_templates": selected,
            "query_oxidation": [target_states],
            "ranked_formulas": ranked,
        }
        candidates = []
        candidate_errors = []

        def reject(error, template_id, template_formula, path, applied=None):
            detail = {
                "formula": formula,
                "template_id": template_id,
                "template_formula": template_formula,
                "template_path": str(path),
                "applied_template_to_query_pairs": applied,
                "error_type": type(error).__name__,
                "error": str(error),
            }
            candidate_errors.append(detail)
            logger.warning("TCSP candidate rejected: %s", json.dumps(detail, ensure_ascii=False))

        similarities = {row["formula"]: row for row in ranked}
        template_hashes = {}
        for template_formula in selected:
            if Composition(template_formula).reduced_formula == comp.reduced_formula:
                continue  # Preserve the original skip AFTER topn selection.
            rows = database.loc[database["full_formula"] == template_formula]
            for _, row in rows.iterrows():
                template_id = str(row["material_id"])
                path = resources.template_dir / f"{template_id}.cif"
                try:
                    component(template_id)
                    template_hashes[str(path)] = digest(path)
                    # Preserve repeated predictions per material ID; no formula-result cache.
                    pairs = replacement_pairs(guess(formula), guess(template_formula))
                    scored = {tuple(pair): pair_euclidean_distance(pair, embeddings) for pair in pairs}
                    template = Structure.from_str(path.read_text(), fmt="cif")
                except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError) as error:
                    reject(error, template_id, template_formula, path)
                    continue
                for replacement, score in sorted(scored.items(), key=lambda item: item[1]):
                    applied = [(old, new) for new, old in replacement]
                    try:
                        structure = element_replace(template, applied)
                        validate_candidate(structure, formula)
                        spacegroup = SpacegroupAnalyzer(structure).get_space_group_number()
                    except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError) as error:
                        reject(error, template_id, template_formula, path, applied)
                        continue
                    metadata = {
                        "candidate_order": len(candidates) + 1,
                        "template_id": template_id,
                        "template_formula": template_formula,
                        "template_path": str(path),
                        "template_sha256": template_hashes[str(path)],
                        "source_database": [str(row["source_database"])],
                        "replacement_pairs_as_returned": [list(pair) for pair in replacement],
                        "applied_template_to_query_pairs": [list(pair) for pair in applied],
                        "replacement_score": score,
                        "template_similarity": similarities[template_formula],
                        "spacegroup_before_relaxation": spacegroup,
                        "composition": structure.composition.as_dict(),
                        "atom_count": len(structure),
                        "oxidation_call_count_at_capture": len(predictions),
                    }
                    candidates.append({"structure": structure, "metadata": metadata})
        if target_space_group is not None:
            accepted = []
            for candidate in candidates:
                meta = candidate["metadata"]
                actual = meta["spacegroup_before_relaxation"]
                if actual == target_space_group:
                    accepted.append(candidate)
                    continue
                candidate_errors.append(
                    {
                        "reason": "space_group_mismatch",
                        "template_id": meta["template_id"],
                        "candidate_order": meta["candidate_order"],
                        "expected": target_space_group,
                        "actual": actual,
                        "error_type": "SpaceGroupMismatch",
                        "error": f"Expected space group {target_space_group}, got {actual}",
                    }
                )
            selection["excluded_space_groups"] = len(candidates) - len(accepted)
            candidates = accepted
        templates_changed = any(digest(Path(path)) != value for path, value in template_hashes.items())
        if hashes != self._hash_resources() or templates_changed:
            raise ValueError("TCSP scientific resources changed during generation")
        if not candidates:
            reasons = "; ".join(
                f"{entry['template_id']}: {entry['error_type']}: {entry['error']}" for entry in candidate_errors
            )
            excluded = selection.get("excluded_space_groups", 0)
            summary = f", {excluded} excluded by space group {target_space_group}" if excluded else ""
            raise ValueError(
                f"No valid TCSP candidates for {formula} (topn={topn}{summary}): "
                + (reasons or "Selected template formulas produced no candidates; topn was not refilled")
            )
        return {
            "candidates": candidates,
            "selection": selection,
            "oxidation_predictions": predictions,
            "candidate_errors": candidate_errors,
            "resource_sha256": {**hashes, **template_hashes},
            "oxidation_filter_fallback_used": fallback_used,
            "algorithm": "TCSP-2.0-normal-path-original-first-row-skip",
        }
