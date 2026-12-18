"""Small disposable TCSP fixtures; never load the external TCSP database/checkpoint."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from pymatgen.core import Composition, Lattice, Structure
from pymatgen.io.cif import CifWriter

from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources
from cryoxplorer.generation.tcsp.core import (
    element_replace,
    formula_euclidean_distance,
    generate_full_anonymized_formula,
    pair_euclidean_distance,
    replacement_pairs,
    validate_candidate,
)

COORDINATES = [[0, 0, 0], [0.5, 0.5, 0.5], [0.5, 0, 0], [0, 0.5, 0], [0, 0, 0.5]]


@pytest.fixture
def resources(tmp_path):
    for name in ("templates", "model", "tokenizer"):
        (tmp_path / name).mkdir()
    database = tmp_path / "data.csv"
    database.write_text(
        "material_id,full_formula,source_database\nself,Sr1Ti1O3,test\n"
        "b2,Ba1Ti1O3,test\nc1,Ca1Ti1O3,test\nb1,Ba1Ti1O3,test\n"
    )
    embeddings = tmp_path / "embeddings.json"
    embeddings.write_text(json.dumps({"Sr": [0], "Ba": [1], "Ca": [1], "Ti": [0], "O": [0]}))
    for name, element in (("b2", "Ba"), ("b1", "Ba"), ("c1", "Ca")):
        structure = Structure(Lattice.cubic(4), [element, "Ti", "O", "O", "O"], COORDINATES)
        CifWriter(structure).write_file(tmp_path / "templates" / f"{name}.cif")
    return TCSPResources(database, tmp_path / "templates", embeddings, tmp_path / "model", tmp_path / "tokenizer")


def predictor(formula):
    from pymatgen.core import Composition

    return {symbol: {"Sr": 2, "Ba": 2, "Ca": 2, "Ti": 4, "O": -2}[symbol] for symbol in Composition(formula).as_dict()}


def test_full_order_scores_predictions_and_read_only_generation(resources, monkeypatch, tmp_path):
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "leave-me")
    cwd = Path.cwd()
    result = TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=2)
    selection = result["selection"]
    assert selection["matching_template_rows"] == 4
    assert selection["skipped_first_row"] == [{"rank": 1, "formula": "Sr1Ti1O3", "score": 0}]
    assert [r["formula"] for r in selection["ranked_formulas"]] == ["Sr1Ti1O3", "Ba1Ti1O3", "Ca1Ti1O3"]
    assert selection["top_templates"] == ["Ba1Ti1O3", "Ca1Ti1O3"]
    assert [c["metadata"]["template_id"] for c in result["candidates"]] == ["b2", "b1", "c1"]
    assert [c["metadata"]["candidate_order"] for c in result["candidates"]] == [1, 2, 3]
    assert len(result["oxidation_predictions"]) == 9
    for candidate in result["candidates"]:
        meta, structure = candidate["metadata"], candidate["structure"]
        assert meta["replacement_score"] == meta["template_similarity"]["score"] == 1
        assert meta["replacement_pairs_as_returned"] in ([["Sr", "Ba"]], [["Sr", "Ca"]])
        assert structure.composition.formula == "Sr1 Ti1 O3"
        np.testing.assert_allclose(structure.lattice.matrix, np.eye(3) * 4, rtol=0, atol=1e-8)
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert Path.cwd() == cwd and os.environ["CUDA_VISIBLE_DEVICES"] == "leave-me"


def test_topn_is_formula_limit_and_self_skip_stays_after_selection(resources):
    generator = TCSPGenerator(resources, predictor=predictor)
    assert len(generator.generate("SrTiO3", topn=1)["candidates"]) == 2
    # A duplicate identical composition in another textual order remains rank 1 after the first row skip.
    text = resources.database.read_text().replace("b2,Ba1Ti1O3", "self2,SrTiO3")
    resources.database.write_text(text)
    with pytest.raises(ValueError, match="Selected template formulas produced no candidates; topn was not refilled"):
        TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=1)


def test_no_compatible_states_preserves_filter_fallback_but_refuses_broken_mapping(resources):
    def incompatible(formula):
        states = predictor(formula)
        if "Sr" not in states:
            states["Ti"] = 3
        return states

    with pytest.raises(ValueError, match="Unsupported TCSP oxidation-state fallback"):
        TCSPGenerator(resources, predictor=incompatible).generate("SrTiO3", topn=1)
    with pytest.raises(ValueError, match="No oxidation-state match"):
        TCSPGenerator(resources, predictor=incompatible).generate("SrTiO3", topn=1, allow_oxidation_fallback=False)


def test_space_group_filter_preserves_candidate_order_and_records_exclusions(resources, monkeypatch):
    from cryoxplorer.generation.tcsp import core

    groups = iter([221, 1, 221, 1, 1])
    monkeypatch.setattr(core.SpacegroupAnalyzer, "get_space_group_number", lambda self: next(groups))
    generator = TCSPGenerator(resources, predictor=predictor)
    result = generator.generate("SrTiO3", topn=2, target_space_group=221)
    assert [c["metadata"]["template_id"] for c in result["candidates"]] == ["b2", "c1"]
    assert result["selection"]["excluded_space_groups"] == 1
    (rejected,) = result["candidate_errors"]
    assert rejected["template_id"] == "b1"
    assert rejected["reason"] == "space_group_mismatch"
    assert rejected["actual"] == 1 and rejected["expected"] == 221
    with pytest.raises(ValueError, match="2 excluded by space group 221.*Expected space group 221"):
        generator.generate("SrTiO3", topn=1, target_space_group=221)


def test_permutations_preserve_pair_direction_and_group_order():
    result = replacement_pairs({"Na": 1, "K": 1, "O": -2}, {"Li": 1, "Cs": 1, "O": -2})
    assert result == [[("Na", "Li"), ("K", "Cs")], [("Na", "Cs"), ("K", "Li")]]
    with pytest.raises(ValueError, match="single-element"):
        replacement_pairs({"Na": 1}, {"K": 1})


def test_composition_and_overlap_validation_is_retained():
    wrong = Structure(Lattice.cubic(4), ["Ca", "Ti", "O", "O", "O"], COORDINATES)
    with pytest.raises(ValueError, match="expected SrTiO3"):
        validate_candidate(wrong, "SrTiO3")
    overlap = Structure(Lattice.cubic(4), ["Sr", "Ti", "O", "O", "O"], [[0, 0, 0]] * 5)
    with pytest.raises(ValueError, match="overlapping"):
        validate_candidate(overlap, "SrTiO3")


def test_missing_distance_embeddings_and_element_group_penalty():
    assert formula_euclidean_distance("SrTiO3", "BaTiO3", {}) == 99999
    assert pair_euclidean_distance([("K", "Sr")], {"K": [3, 4], "Sr": [0, 0]}) == 6


def test_original_anonymous_formula_order_and_full_counts_are_preserved():
    assert generate_full_anonymized_formula("SrTiO3") == "ABC3"
    assert generate_full_anonymized_formula("Sr2Ti2O6") == "A2B2C6"
    assert generate_full_anonymized_formula("O3SrTi") == "A3BC"


@pytest.mark.parametrize("topn", [0, -1, True, 1.5])
def test_invalid_topn(resources, topn):
    with pytest.raises(ValueError, match="topn"):
        TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=topn)


def test_empty_lookup_fractional_formula_and_resource_mutation(resources):
    generator = TCSPGenerator(resources, predictor=predictor)
    with pytest.raises(ValueError, match="fractional"):
        generator.generate("Sr0.5TiO3")
    with pytest.raises(ValueError, match="No TCSP templates"):
        generator.generate("Sr2TiO4")
    generator.generate("SrTiO3", topn=1)
    resources.embeddings.write_text(resources.embeddings.read_text() + "\n")
    with pytest.raises(ValueError, match="resources changed"):
        generator.generate("SrTiO3", topn=1)


def test_candidate_rejects_incorrect_composition_in_generation(resources, caplog):
    path = resources.template_dir / "b2.cif"
    path.write_text(path.read_text().replace("Ba", "Ca"))
    result = TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=1)
    assert [c["metadata"]["template_id"] for c in result["candidates"]] == ["b1"]
    (error,) = result["candidate_errors"]
    assert error["formula"] == "SrTiO3" and error["template_id"] == "b2"
    assert "expected SrTiO3" in error["error"] and "b2" in caplog.text


@pytest.mark.parametrize(
    "species,mapping,expected",
    [
        (["Ba", "Ca"], [("Ba", "Ca"), ("Ca", "Sr")], ["Ca", "Sr"]),
        (
            ["S", "Sc", "C", "Co", "P", "Pa", "O"],
            [("S", "Se"), ("C", "N"), ("P", "As")],
            ["Se", "Sc", "N", "Co", "As", "Pa", "O"],
        ),
        (["Na", "Li", "Na"], [("Na", "Li"), ("Li", "Na")], ["Li", "Na", "Li"]),
        (["Ba", "Ti", "O", "O", "O"], [("Ba", "Sr"), ("Ti", "Zr")], ["Sr", "Zr", "O", "O", "O"]),
        (["Na", "Cl"], [], ["Na", "Cl"]),
    ],
)
def test_species_mapping_preserves_sites_geometry_properties_and_pbc(species, mapping, expected):
    lattice = Lattice([[10, 0, 0], [0.2, 11, 0], [0.1, 0.3, 12]], pbc=(True, False, True))
    coordinates = [[i / len(species), 0.2, 0.3] for i in range(len(species))]
    source = Structure(
        lattice, species, coordinates, site_properties={"tag": list(range(len(species)))}, properties={"origin": "test"}
    )
    before = source.as_dict()
    actual = element_replace(source, mapping)
    assert [site.specie.symbol for site in actual] == expected  # Check each site, not just counts.
    assert actual is not source and source.as_dict() == before
    assert len(actual) == len(source) and actual.lattice.pbc == source.lattice.pbc
    assert actual.site_properties == source.site_properties and actual.properties == source.properties
    np.testing.assert_array_equal(actual.lattice.matrix, source.lattice.matrix)
    np.testing.assert_array_equal(actual.lattice.abc, source.lattice.abc)
    np.testing.assert_array_equal(actual.lattice.angles, source.lattice.angles)
    np.testing.assert_array_equal(actual.frac_coords, source.frac_coords)


@pytest.mark.parametrize(
    "formula,template_id,mapping",
    [
        ("GaCo", "mp-2444", [("Rh", "Ga"), ("Ga", "Co")]),
        ("PaO", "mp-1476", [("S", "O"), ("Sc", "Pa")]),
    ],
)
def test_actual_failed_templates_species_and_cif_roundtrip(tmp_path, formula, template_id, mapping):
    path = Path(__file__).resolve().parents[1] / "fixtures/tcsp" / f"{template_id}.cif"
    original_bytes = path.read_bytes()
    source = Structure.from_str(original_bytes.decode(), fmt="cif")
    actual = element_replace(source, mapping)
    validate_candidate(actual, formula)
    assert len(actual) == len(source) == 2
    expected_species = [dict(mapping).get(site.specie.symbol, site.specie.symbol) for site in source]
    assert [site.specie.symbol for site in actual] == expected_species
    assert actual.composition == Composition(formula)
    np.testing.assert_array_equal(actual.lattice.matrix, source.lattice.matrix)
    np.testing.assert_array_equal(actual.frac_coords, source.frac_coords)
    assert actual.lattice.pbc == source.lattice.pbc
    output = tmp_path / f"{formula}.cif"
    CifWriter(actual, significant_figures=12).write_file(output)
    restored = Structure.from_file(output)
    assert len(restored) == 2 and restored.composition == Composition(formula)
    np.testing.assert_allclose(restored.lattice.matrix, source.lattice.matrix, rtol=0, atol=1e-8)
    for site, expected in zip(source, expected_species):
        matches = [
            other
            for other in restored
            if np.allclose(
                (other.frac_coords - site.frac_coords) - np.rint(other.frac_coords - site.frac_coords), 0, atol=1e-8
            )
        ]
        assert len(matches) == 1 and matches[0].specie.symbol == expected
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize("problem", ["corrupt", "missing"])
def test_bad_template_is_logged_and_later_templates_continue(resources, caplog, problem):
    path = resources.template_dir / "b2.cif"
    if problem == "missing":
        path.unlink()
    else:
        path.write_text("this is not a CIF")
    result = TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=2)
    assert [c["metadata"]["template_id"] for c in result["candidates"]] == ["b1", "c1"]
    assert [c["metadata"]["candidate_order"] for c in result["candidates"]] == [1, 2]
    (error,) = result["candidate_errors"]
    assert error["formula"] == "SrTiO3" and error["template_id"] == "b2"
    assert error["error"] and error["template_path"] == str(path)
    assert error["applied_template_to_query_pairs"] is None
    assert '"template_id": "b2"' in caplog.text and '"formula": "SrTiO3"' in caplog.text


def test_failed_mapping_does_not_abort_other_mappings(resources, monkeypatch, caplog):
    from cryoxplorer.generation.tcsp import core

    original = core.element_replace
    calls = []

    def flaky(structure, mapping):
        calls.append(mapping)
        if len(calls) == 1:
            raise RuntimeError("deliberate species replacement failure")
        return original(structure, mapping)

    monkeypatch.setattr(core, "element_replace", flaky)
    result = TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=2)
    assert len(calls) == 3 and len(result["candidates"]) == 2
    (error,) = result["candidate_errors"]
    assert error["error_type"] == "RuntimeError" and error["applied_template_to_query_pairs"] == [("Ba", "Sr")]
    assert "deliberate species replacement failure" in caplog.text


def test_all_invalid_templates_raise_with_each_reason(resources, caplog):
    (resources.template_dir / "b2.cif").write_text("bad CIF")
    (resources.template_dir / "b1.cif").unlink()
    with pytest.raises(ValueError, match="No valid TCSP candidates for SrTiO3") as error:
        TCSPGenerator(resources, predictor=predictor).generate("SrTiO3", topn=1)
    assert "b2: ValueError" in str(error.value) and "b1: FileNotFoundError" in str(error.value)
    assert sum("TCSP candidate rejected" in record.message for record in caplog.records) == 2


def test_import_and_constructor_do_not_import_torch_transformers_or_chgnet(tmp_path):
    default = """import sys
from cryoxplorer.generation.registry import GENERATORS
assert 'airss' in GENERATORS
assert not any(name.startswith('cryoxplorer.generation.tcsp') for name in sys.modules)
assert not any(name in sys.modules for name in ('torch', 'transformers', 'chgnet'))
"""
    subprocess.run([sys.executable, "-B", "-c", default], check=True)
    code = f"""import sys
from pathlib import Path
from cryoxplorer.generation.tcsp import TCSPGenerator, TCSPResources
r = TCSPResources(*([Path({str(tmp_path)!r})] * 5))
generator = TCSPGenerator(r)
assert not any(name in sys.modules for name in ('torch', 'transformers', 'chgnet'))
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True)


def test_local_predictor_loads_once_last_token_wins_and_position_limit(tmp_path, monkeypatch):
    pytest.importorskip("transformers")
    import torch
    from transformers import BertConfig, BertForTokenClassification

    from cryoxplorer.generation.tcsp.bertos import BertosPredictor

    model_dir, tokenizer_dir = tmp_path / "model", tmp_path / "tokenizer"
    tokenizer_dir.mkdir()
    (tokenizer_dir / "vocab.txt").write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\nSr\nTi\nO\nNb  \nRe  \n")
    config = BertConfig(
        vocab_size=10,
        hidden_size=8,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=16,
        num_labels=14,
        max_position_embeddings=20,
    )
    model = BertForTokenClassification(config)
    with torch.no_grad():
        model.classifier.weight.zero_()
        model.classifier.bias.zero_()
        model.classifier.bias[7] = 1
    model.save_pretrained(model_dir)
    guess = BertosPredictor(model_dir, tokenizer_dir)
    assert guess._model is None
    assert guess("SrTiO3") == {"Sr": 2, "Ti": 2, "O": 2}
    loaded = guess._model
    assert guess._tokenizer.encode("Sr Ti O O O ", add_special_tokens=True) == [2, 5, 6, 7, 7, 7, 3]
    assert guess._tokenizer.encode("Nb Re ", add_special_tokens=True) == [2, 1, 1, 3]
    assert guess._tokenizer.get_vocab()["Nb  "] == 8
    assert guess._tokenizer.get_vocab()["Re  "] == 9
    assert not loaded.training
    assert guess("SrTiO3") == {"Sr": 2, "Ti": 2, "O": 2}
    assert guess._model is loaded

    def forward(tokens):
        from types import SimpleNamespace

        logits = torch.zeros((1, 7, 14))
        for i, label in enumerate([5, 7, 9, 3, 4, 5, 5]):
            logits[0, i, label] = 1
        return SimpleNamespace(logits=logits)

    monkeypatch.setattr(loaded, "forward", forward)
    assert guess("SrTiO3") == {"Sr": 2, "Ti": 4, "O": 0}
    loaded.config.max_position_embeddings = 3
    with pytest.raises(ValueError, match="position limit"):
        guess("SrTiO3")
    broken = tmp_path / "wrong-tokenizer"
    broken.mkdir()
    (broken / "vocab.txt").write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\n")
    with pytest.raises(ValueError, match="vocabulary does not match"):
        BertosPredictor(model_dir, broken)("SrTiO3")


def test_same_valence_unequal_counts_does_not_silently_accept_wrong_permutation(resources):
    from pymatgen.core import Composition

    resources.database.write_text("material_id,full_formula,source_database\nself,Sr1Ca2O3,test\nmixed,Ba1Mg2O3,test\n")
    resources.embeddings.write_text(json.dumps({symbol: [0] for symbol in ("Sr", "Ca", "Ba", "Mg", "O")}))
    coordinates = [[0, 0, 0], [0.5, 0.5, 0], [0.5, 0, 0.5], [0, 0.5, 0.5], [0.5, 0, 0], [0, 0.5, 0]]
    structure = Structure(Lattice.cubic(6), ["Ba", "Mg", "Mg", "O", "O", "O"], coordinates)
    CifWriter(structure).write_file(resources.template_dir / "mixed.cif")

    def same_valence(formula):
        return {symbol: -2 if symbol == "O" else 2 for symbol in Composition(formula).as_dict()}

    result = TCSPGenerator(resources, predictor=same_valence).generate("Sr1Ca2O3", topn=1)
    assert len(result["candidates"]) == 1
    assert result["candidates"][0]["structure"].composition == Composition("Sr1Ca2O3")
    (error,) = result["candidate_errors"]
    assert error["template_id"] == "mixed" and "expected Sr1Ca2O3" in error["error"]


@pytest.mark.parametrize("field", ["missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs"])
def test_predictor_refuses_incomplete_loading_report(tmp_path, monkeypatch, field):
    pytest.importorskip("transformers")
    from types import SimpleNamespace

    from transformers import AutoModelForTokenClassification

    from cryoxplorer.generation.tcsp.bertos import BertosPredictor

    model_dir, tokenizer_dir = tmp_path / "model", tmp_path / "tokenizer"
    model_dir.mkdir()
    tokenizer_dir.mkdir()
    (tokenizer_dir / "vocab.txt").write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\nSr\nTi\nO\n")
    model = SimpleNamespace(config=SimpleNamespace(num_labels=14, vocab_size=8))
    monkeypatch.setattr(
        AutoModelForTokenClassification,
        "from_pretrained",
        lambda *args, **kwargs: (model, {field: ["incomplete checkpoint"]}),
    )
    predictor = BertosPredictor(model_dir, tokenizer_dir)
    with pytest.raises(ValueError, match="complete 14-label"):
        predictor("SrTiO3")
    assert predictor._model is None and predictor._tokenizer is None


def test_preparation_filters_before_truncation_and_freezes_counts(resources, monkeypatch, tmp_path):
    from dataclasses import asdict

    from cryoxplorer.generation import tcsp, worker
    from cryoxplorer.generation.tcsp import core, preparation

    groups = iter([1, 221, 221])
    monkeypatch.setattr(core.SpacegroupAnalyzer, "get_space_group_number", lambda self: next(groups))
    monkeypatch.setattr(tcsp, "TCSPGenerator", lambda paths: TCSPGenerator(paths, predictor=predictor))
    config = {
        "resource_root": str(tmp_path),
        **{key: str(path) for key, path in asdict(resources).items()},
        "target_space_group": 221,
        "save_metadata": True,
        "topn": 2,
    }
    work = tmp_path / "stage"
    work.mkdir()
    result = preparation.prepare("SrTiO3", None, work, config, num_structures=1)
    (cell,) = result["cells"]
    metadata = json.loads(cell.with_suffix(".json").read_text())["metadata"]
    assert metadata["template_id"] == "b1" and metadata["candidate_order"] == 2
    spec = {"generator": "tcsp", "generator_config": config, "generator_assets": preparation.resource_hashes(config)}
    worker.write_prepared({"config_hash": "example", "spec": spec}, "SrTiO3", work, result)
    saved = json.loads((work / "prepared.json").read_text())
    assert saved["generated_count"] == 3
    assert saved["excluded_space_groups"] == 1
    assert saved["candidate_errors"][0]["template_id"] == "b2"
    assert len(saved["entries"]) == 1
