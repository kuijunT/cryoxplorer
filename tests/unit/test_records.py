import json

import pytest

from cryoxplorer.records import commit_candidate, parse_res, progress, validate_commit


def write_res(path, *, converged=True, energy="-1", atoms=1):
    path.write_text(f"TITL native 0 64 {energy} 0 0 {atoms}\nREM ML Relax converged {converged}\n"
                    "CELL 1 4 4 4 90 90 90\nSFAC Si\nSi 1 0 0 0 1\nEND\n")
    return path


def test_candidate_commit_is_idempotent_and_cache_is_not_authoritative(tmp_path, result_store):
    raw = tmp_path / "input.cell"
    raw.write_text("Si input")
    result = write_res(tmp_path / "native.res")
    directory = result_store() / "Si"
    record = commit_candidate(directory, 1, "CONVERGED", raw=raw, result=result, metadata={"native_id": "native"})
    assert commit_candidate(directory, 1, "CONVERGED", raw=raw, result=result, metadata={"native_id": "native"}) == record
    assert progress(directory)["converged"] == 1
    metadata = directory / "records/a00000001.json"
    changed = json.loads(metadata.read_text())
    changed["energy_ev"] = -999
    metadata.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="metadata"):
        progress(directory)


@pytest.mark.parametrize("mutation", ["missing_flag", "nan", "missing_end", "wrong_count", "singular"])
def test_res_rejects_incomplete_or_nonfinite_science(tmp_path, mutation):
    path = write_res(tmp_path / "native.res")
    text = path.read_text()
    if mutation == "missing_flag":
        text = text.replace("REM ML Relax converged True\n", "")
    elif mutation == "nan":
        text = text.replace("64 -1", "64 nan")
    elif mutation == "missing_end":
        text = text.replace("END\n", "")
    elif mutation == "wrong_count":
        text = text.replace("0 0 1\n", "0 0 2\n", 1)
    else:
        text = text.replace("90 90 90", "1 1 179")
    path.write_text(text)
    with pytest.raises(ValueError):
        parse_res(path)


def test_nonconvergence_cannot_count_as_success(tmp_path, result_store):
    raw = tmp_path / "input.cell"
    raw.write_text("input")
    res = write_res(tmp_path / "native.res", converged=False)
    with pytest.raises(ValueError, match="convergence"):
        commit_candidate(result_store() / "Si", 1, "CONVERGED", raw=raw, result=res,
                         metadata={"native_id": "native"})
    assert not list((tmp_path / "store/Si/records").glob("*.json"))


def test_store_symlink_cannot_publish_outside_formula(tmp_path, result_store):
    outside = tmp_path / "outside"
    outside.mkdir()
    directory = result_store() / "Si"
    directory.mkdir()
    (directory / "records").symlink_to(outside)
    raw = tmp_path / "input.cell"
    raw.write_text("input")
    with pytest.raises(ValueError, match="symlink"):
        commit_candidate(directory, 1, "GENERATED", raw=raw)
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("mutation", ["old_schema", "missing_input", "missing_hash"])
def test_single_input_contract_rejects_invalid_records(tmp_path, result_store, mutation):
    from cryoxplorer.records import artifact_path

    raw = tmp_path / "native.cell"
    raw.write_bytes(b"initial candidate")
    directory = result_store() / "Si"
    record = commit_candidate(directory, 1, "GENERATED", raw=raw)
    if mutation == "old_schema":
        record["schema_version"] = 2
    elif mutation == "missing_input":
        artifact_path(directory, record["input_path"]).unlink()
    else:
        record.pop("input_sha256")
    with pytest.raises((ValueError, OSError)):
        validate_commit(directory, record)
