"""Pinned CrystalFlow sampler; private outputs, full formula counts and bounded conversion."""

import os
import random
import sys
from pathlib import Path

from cryox_cells import export, verify


def _sample_options(config):
    """Keep the original CSP and DNG schedules when loading records without explicit controls."""
    csp = not config["predict_types"]
    steps = config["ode_steps"]
    options = {
        "N": steps,
        "step_lr": 1 / steps,
        "anneal_coords": config.get("anneal_coords", csp),
        "anneal_lattice": config.get("anneal_lattice", False),
        "anneal_slope": config.get("anneal_slope", 5.0 if csp else 0.0),
        "anneal_offset": config.get("anneal_offset", 0.0),
    }
    if csp:
        options["return_traj"] = False
    return options


def prepare(formula, template, workdir, config, num_structures=None):
    if config["predict_types"]:
        raise ValueError("DNG checkpoint cannot accept formula input")
    return prepare_task(
        {"generation_mode": "formula", "conditions": {"formula": formula}}, template, workdir, config, num_structures
    )


def prepare_task(request, template, workdir, config, num_structures=None):
    verify(config, __file__, "crystalflow")
    import numpy as np
    import torch
    from torch_geometric.loader import DataLoader

    source = Path(config["source_root"])
    os.environ["PROJECT_ROOT"] = str(source)
    sys.path.insert(0, str(source / "scripts"))
    from importlib import import_module

    from eval_utils import get_crystals_list, load_model
    from sample import get_pymatgen

    native = import_module("generation" if config["predict_types"] else "sample")
    model, _, _ = load_model(Path(config["model_dir"]), load_data=False)
    checkpoints = list(Path(config["model_dir"]).glob("*.ckpt"))
    if len(checkpoints) != 1 or bool(model.pred_type) != config["predict_types"]:
        raise ValueError("Checkpoint selection or pred_type mismatch")
    state = torch.load(checkpoints[0], map_location="cpu")["state_dict"]
    actual = model.state_dict()
    if set(state) != set(actual) or any(not torch.equal(state[k], actual[k].cpu()) for k in state):
        raise ValueError("CrystalFlow checkpoint did not load exactly")
    if any(getattr(model, name, None) is None for name in ("lattice_scaler", "scalers", "scaler")):
        raise ValueError("CrystalFlow scalers did not load")
    random.seed(config["seed"])
    np.random.seed(config["seed"])
    torch.manual_seed(config["seed"])
    torch.cuda.manual_seed_all(config["seed"])
    total = 1 if num_structures is None else num_structures
    dataset = (
        native.SampleDataset("mp_20", total, {})
        if config["predict_types"]
        else native.SampleDataset(request["conditions"]["formula"], total, {})
    )
    loader = DataLoader(dataset, batch_size=config["sampling_batch_size"])
    kwargs = _sample_options(config)
    model.to("cuda")
    with torch.no_grad():
        frac, species, lattices, lengths, angles, counts, *_ = native.diffusion(loader, model, **kwargs)
    rows = [get_pymatgen(row) for row in get_crystals_list(frac, species, lengths, angles, counts)]
    if len(rows) != total:
        raise ValueError("Unexpected CrystalFlow endpoint count")
    if not config["predict_types"]:
        import chemparse

        expected = chemparse.parse_formula(request["conditions"]["formula"])
        if any(row is not None and row.composition.get_el_amt_dict() != expected for row in rows):
            raise ValueError("CSP failed to preserve full cell counts")
    return export(rows, workdir, len(rows), [])
