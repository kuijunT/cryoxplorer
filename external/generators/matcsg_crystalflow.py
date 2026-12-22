"""Pinned CrystalFlow sampler; private outputs, full formula counts and bounded conversion."""

import hashlib
import json
import os
import random
import sys
from pathlib import Path

from matcsg_cells import export, verify

# Digests of sorted tensor names, dtypes, shapes and bytes from the verified release
# state_dicts. Native load_from_checkpoint uses strict=False, so check the loaded state.
_STATE_DIGESTS = {
    "CSP-mp-20": "0e97a5a6caef8d8d6c02b5e913f74b421be87a63b7a0cd2602f098879d1b625d",
    "CSP-mp-calypso-60": "4c3d65bfa48e32697086a82ed222fbdbe2c328f00f5475f60859d00e57baf7ff",
    "DNG-mp-20-Ef": "3b1cc17eb31b8c6d42d84208dc297d12aedc5921d04a57c01895c0c7007979a2",
    "DNG-mp-20": "05bcc38a37489408249e4827d223864adf0731da2dcbf5fb5ef5691b3471081c",
}


def _state_digest(state):
    """Compare weights without deserializing a second Lightning checkpoint."""
    digest = hashlib.sha256()
    for name, tensor in sorted(state.items()):
        data = tensor.detach().cpu().contiguous().numpy()
        digest.update(json.dumps([name, str(data.dtype), data.shape]).encode())
        digest.update(data.tobytes())
    return digest.hexdigest()


def _sample_options(config):
    """Keep the original CSP and DNG schedules when loading records without explicit controls."""
    csp = not config["predict_types"]
    steps = config["ode_steps"]
    options = {
        "N": steps,
        "step_lr": config.get("step_lr", 1 / steps),
        "anneal_coords": config.get("anneal_coords", csp),
        "anneal_lattice": config.get("anneal_lattice", False),
        "anneal_slope": config.get("anneal_slope", 5.0 if csp else 0.0),
        "anneal_offset": config.get("anneal_offset", 0.0),
    }
    if "guide_factor" in config:
        options["guide_factor"] = config["guide_factor"]
    if not csp and config.get("anneal_type"):
        options["anneal_type"] = True
    if csp:
        options["return_traj"] = False
    return options


def _scaled_targets(request, model, cfg):
    """Match the pinned native scalar transform including the CSP pressure scaler index."""
    if request["generation_mode"] != "property":
        return {}
    values = {k: v for k, v in request["conditions"].items() if k != "formula"}
    if not values or set(model.cond_emb.cond_keys) != set(values):
        raise ValueError("CrystalFlow conditions disagree with loaded model")
    targets = {}
    for key, value in values.items():
        scaler = model.scalers[list(cfg.data.properties).index(key)]
        target = scaler.transform(value)
        if target.numel() != 1 or not target.isfinite().all():
            raise ValueError(f"Invalid normalized CrystalFlow {key}")
        targets[key] = target
    return targets


def _write_batch(directory, trajectory, offset):
    """Stream each sample with its own atom types, cell and fractional coordinates at each step."""
    from ase import Atoms
    from ase.io import write

    coords = trajectory["all_frac_coords"].detach().cpu().numpy()
    cells = trajectory["all_lattices"].detach().cpu().numpy()
    types = trajectory["atom_types"].detach().cpu().numpy()
    start = 0
    for i, count in enumerate(trajectory["num_atoms"].tolist()):
        atoms = slice(start, start + count)
        with (directory / f"sample-{offset + i + 1:06d}.extxyz").open("x") as stream:
            for step, xyz in enumerate(coords):
                species = types[step] if types.ndim == 2 else types
                frame = Atoms(numbers=species[atoms], cell=cells[step, i], scaled_positions=xyz[atoms], pbc=True)
                frame.info["step"] = step
                write(stream, frame, format="extxyz")
        start += count


def _recorded_samples(loader, model, options, directory):
    """Use the same sampler as native.diffusion, which discards the DNG trajectory."""
    from eval_utils import get_crystals_list, lattices_to_params_shape

    directory.mkdir()
    rows = []
    for batch in loader:
        result, trajectory = model.sample(batch.cuda(), **{k: v for k, v in options.items() if k != "return_traj"})
        _write_batch(directory, trajectory, len(rows))
        lengths, angles = lattices_to_params_shape(result["lattices"].detach().cpu())
        rows.extend(
            get_crystals_list(
                result["frac_coords"].cpu(), result["atom_types"].cpu(), lengths, angles, result["num_atoms"].cpu()
            )
        )
    return rows


def prepare(formula, template, workdir, config, num_structures=None):
    if config.get("guide_factor") is not None:
        raise ValueError("Guided CrystalFlow requires a property task")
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
    model, _, cfg = load_model(Path(config["model_dir"]), load_data=False)
    checkpoints = list(Path(config["model_dir"]).glob("*.ckpt"))
    if len(checkpoints) != 1 or bool(model.pred_type) != config["predict_types"]:
        raise ValueError("Checkpoint selection or pred_type mismatch")
    default_id = "DNG-mp-20" if config["predict_types"] else "CSP-mp-20"
    if _state_digest(model.state_dict()) != _STATE_DIGESTS[config.get("model_id", default_id)]:
        raise ValueError("CrystalFlow checkpoint did not load exactly")
    if any(getattr(model, name, None) is None for name in ("lattice_scaler", "scalers", "scaler")):
        raise ValueError("CrystalFlow scalers did not load")
    random.seed(config["seed"])
    np.random.seed(config["seed"])
    torch.manual_seed(config["seed"])
    torch.cuda.manual_seed_all(config["seed"])
    total = 1 if num_structures is None else num_structures
    targets = _scaled_targets(request, model, cfg)
    prior = config.get("dataset", "mp_20") if config["predict_types"] else request["conditions"]["formula"]
    dataset = native.SampleDataset(prior, total, targets)
    loader = DataLoader(dataset, batch_size=config["sampling_batch_size"])
    kwargs = _sample_options(config)
    model.to("cuda")
    with torch.no_grad():
        if config.get("record_trajectories"):
            samples = _recorded_samples(loader, model, kwargs, workdir / "generation-trajectories")
        else:
            frac, species, lattices, lengths, angles, counts, *_ = native.diffusion(loader, model, **kwargs)
            samples = get_crystals_list(frac, species, lengths, angles, counts)
    rows = [get_pymatgen(row) for row in samples]
    if len(rows) != total:
        raise ValueError("Unexpected CrystalFlow endpoint count")
    if not config["predict_types"]:
        import chemparse

        expected = chemparse.parse_formula(request["conditions"]["formula"])
        if any(row is not None and row.composition.get_el_amt_dict() != expected for row in rows):
            raise ValueError("CSP failed to preserve full cell counts")
    return export(rows, workdir, len(rows), [])
