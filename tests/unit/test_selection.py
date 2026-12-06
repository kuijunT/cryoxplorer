import pytest

from cryoxplorer.evaluation import copy_selected_structures, select_lowest_energy_structures
from cryoxplorer.records import commit_candidate


def add_result(root, attempt, energy, atoms=1, converged=True):
    raw = root / f"raw-{attempt}.cell"
    raw.write_text("Si input")
    result = root / f"native-{attempt}.res"
    rows = "".join(f"Si 1 0 0 {index / atoms} 1\n" for index in range(atoms))
    result.write_text(
        f"TITL native-{attempt} 0 64 {energy} 0 0 {atoms}\nREM ML Relax converged {converged}\n"
        "CELL 1 4 4 4 90 90 90\nSFAC Si\n" + rows + "END\n"
    )
    return commit_candidate(
        root / "Si",
        attempt,
        "CONVERGED" if converged else "NONCONVERGED",
        raw=raw,
        result=result,
        metadata={"native_id": f"native-{attempt}"},
    )


def test_selects_lowest_converged_by_enthalpy_per_atom(result_store):
    root = result_store()
    add_result(root, 1, -4, 2)
    add_result(root, 2, -3)
    add_result(root, 3, -10, 10)
    add_result(root, 4, -100, converged=False)
    selected = select_lowest_energy_structures("Si", 2, root)
    assert [row.candidate_id for row in selected] == ["native-2", "native-1"]
    assert [row.enthalpy_per_atom_ev for row in selected] == [-3, -2]


def test_explicit_run_is_required_and_partial_results_can_be_selected(result_store, tmp_path):
    root = result_store()
    add_result(root, 1, -2)
    assert select_lowest_energy_structures("Si", 1, root)[0].candidate_id == "native-1"
    with pytest.raises(FileNotFoundError):
        select_lowest_energy_structures("Si", 1, tmp_path / "unknown")


def test_selection_rejects_bad_count_missing_formula_or_insufficient_results(result_store):
    root = result_store()
    add_result(root, 1, -2)
    for formula, count in [("Si", 0), ("Ge", 1), ("Si", 2)]:
        with pytest.raises(ValueError):
            select_lowest_energy_structures(formula, count, root)


def test_copies_selected_without_overwriting_conflicts(result_store, tmp_path):
    root = result_store()
    add_result(root, 1, -2)
    add_result(root, 2, -1)
    selected = select_lowest_energy_structures("Si", 2, root)
    destination = tmp_path / "copied"
    copied = copy_selected_structures(selected, destination)
    assert all(path.is_file() for path in copied)
    assert all(row.result_path.is_file() for row in selected)
    copied[0].write_text("conflicting data")
    with pytest.raises(FileExistsError):
        copy_selected_structures(selected, destination)
