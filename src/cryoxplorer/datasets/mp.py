"""Shared Materials Project query and document normalization helpers."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

from pymatgen.core import Structure

from cryoxplorer.datasets.schema import normalize_structure

DEFAULT_MP_TIMEOUT = 180
MP_STRUCTURE_FIELDS = ("material_id", "structure", "energy_above_hull")


def normalize_material_id(value: Any) -> str:
    """Convert an MPID-like value to a plain string."""
    return str(value.string) if hasattr(value, "string") else str(value)


def query_mp_documents(
    api_key: str,
    *,
    material_ids: Sequence[str] = (),
    formulas: Sequence[str] = (),
    timeout: int = DEFAULT_MP_TIMEOUT,
) -> list[Any]:
    """Fetch MP summary documents for exact IDs and formulas using one client session."""
    documents: list[Any] = []
    try:
        from mp_api.client import MPRester

        with MPRester(api_key, timeout=timeout) as mpr:
            if material_ids:
                documents.extend(
                    mpr.materials.summary.search(
                        material_ids=list(material_ids),
                        deprecated=False,
                        all_fields=False,
                        fields=list(MP_STRUCTURE_FIELDS),
                    )
                )
            if formulas:
                documents.extend(
                    mpr.materials.summary.search(
                        formula=list(formulas),
                        deprecated=False,
                        all_fields=False,
                        fields=list(MP_STRUCTURE_FIELDS),
                    )
                )
    except Exception as error:
        raise RuntimeError(f"Materials Project 查询失败：{error}") from error
    return documents


def index_mp_structures(
    documents: Iterable[Any],
) -> tuple[dict[str, list[tuple[float, Structure]]], dict[str, list[tuple[float, str, Structure]]]]:
    """Index valid MP structures by material ID and reduced formula."""
    by_id: dict[str, list[tuple[float, Structure]]] = {}
    by_formula: dict[str, list[tuple[float, str, Structure]]] = {}
    for document in documents:
        structure = normalize_structure(document_value(document, "structure"))
        if structure is None or not structure.is_ordered:
            continue
        material_id = normalize_material_id(document_value(document, "material_id"))
        energy = normalize_energy(document_value(document, "energy_above_hull"))
        formula = structure.composition.reduced_formula
        by_id.setdefault(material_id, []).append((energy, structure))
        by_formula.setdefault(formula, []).append((energy, material_id, structure))
    return by_id, by_formula


def select_mp_structure(
    by_id: dict[str, list[tuple[float, Structure]]],
    by_formula: dict[str, list[tuple[float, str, Structure]]],
    *,
    formula: str,
    material_id: str,
) -> tuple[str, Structure, float] | None:
    """Select an exact material ID, or the lowest-energy candidate for a formula."""
    if material_id.startswith("mp-"):
        for energy, structure in sorted(by_id.get(material_id, []), key=lambda item: item[0]):
            if not formula or structure.composition.reduced_formula == formula:
                return material_id, structure, energy
        return None
    candidates = by_formula.get(formula, [])
    if not candidates:
        return None
    energy, selected_id, structure = min(candidates, key=lambda item: (item[0], item[1]))
    return selected_id, structure, energy


def document_value(document: Any, field: str) -> Any:
    """Read one field from an MP document represented as an object or dictionary."""
    return document.get(field) if isinstance(document, dict) else getattr(document, field, None)


def normalize_energy(value: Any) -> float:
    """Convert missing, invalid, or non-finite energies to positive infinity."""
    try:
        energy = float(value) if value is not None else math.inf
    except (TypeError, ValueError):
        return math.inf
    return energy if math.isfinite(energy) else math.inf
