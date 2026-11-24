"""Standalone upstream smoke test; run only inside a Slurm GPU allocation."""
import argparse
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["mg-base", "mg-chemical", "cf-csp", "cf-dng"])
parser.add_argument("model", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
assert os.environ.get("SLURM_JOB_ID"), "A formal Slurm GPU allocation is required"
args.output.mkdir(parents=True, exist_ok=False)
started = time.monotonic()

import numpy as np
import torch
from pymatgen.core import Lattice, Structure

assert torch.cuda.is_available(), "CUDA is unavailable; do not silently fall back to CPU"
random.seed(2718)
np.random.seed(2718)
torch.manual_seed(2718)
torch.cuda.manual_seed_all(2718)
torch.set_num_threads(2)
info = dict(mode=args.mode, job_id=os.environ["SLURM_JOB_ID"], python=sys.version,
            torch=torch.__version__, cuda=torch.version.cuda, gpu=torch.cuda.get_device_name(0),
            seed=2718, requested=2, model=str(args.model.resolve()),
            nvidia_smi=subprocess.check_output(["nvidia-smi"], text=True))
(args.output / "environment.json").write_text(json.dumps(info, indent=2))

if args.mode.startswith("mg-"):
    from mattergen.scripts.generate import main
    kwargs = {}
    if args.mode == "mg-chemical":
        kwargs = dict(properties_to_condition_on={"chemical_system": "Li-O"}, diffusion_guidance_factor=2.0)
    structures = main(output_path=str(args.output / "native"), model_path=str(args.model),
                      batch_size=2, num_batches=1, seed=2718, record_trajectories=False, **kwargs)
    import ase.io
    from zipfile import ZipFile
    native_xyz = list((args.output / "native").glob("*.extxyz"))
    native_zip = list((args.output / "native").glob("*.zip"))
    assert len(native_xyz) == len(native_zip) == 1
    native_atoms = ase.io.read(native_xyz[0], index=":")
    assert len(native_atoms) == len(structures)
    with ZipFile(native_zip[0]) as archive:
        cifs = [name for name in archive.namelist() if name.endswith(".cif")]
        assert len(cifs) == len(structures) and archive.testzip() is None
        for structure, atoms, name in zip(structures, native_atoms, cifs):
            disk = Structure.from_str(archive.read(name).decode(), fmt="cif", primitive=False)
            assert disk.composition == structure.composition and len(disk) == len(structure)
            assert len(atoms) == len(structure)
            assert np.allclose(atoms.cell.array, structure.lattice.matrix)
else:
    source = Path("/home/taokuijun/packages/crystalflow")
    os.environ["PROJECT_ROOT"] = str(source)
    sys.path.insert(0, str(source / "scripts"))
    from eval_utils import get_crystals_list, load_model
    from torch_geometric.loader import DataLoader
    from sample import get_pymatgen

    ckpts = list(args.model.glob("*.ckpt"))
    assert len(ckpts) == 1, f"Ambiguous checkpoint: {ckpts}"
    model, _, config = load_model(args.model.resolve(), load_data=False)
    expected_pred_type = args.mode == "cf-dng"
    assert bool(model.pred_type) == expected_pred_type
    state = torch.load(ckpts[0], map_location="cpu")["state_dict"]
    actual = model.state_dict()
    missing, extra = sorted(set(actual) - set(state)), sorted(set(state) - set(actual))
    mismatched = [k for k in set(actual) & set(state)
                  if actual[k].shape != state[k].shape or not torch.equal(actual[k].cpu(), state[k].cpu())]
    audit = dict(checkpoint=str(ckpts[0]), pred_type=model.pred_type,
                 missing=missing, extra=extra, mismatched=mismatched,
                 scaler_attributes={k: repr(getattr(model, k, None))
                                    for k in ("lattice_scaler", "scalers", "scaler")})
    (args.output / "load-audit.json").write_text(json.dumps(audit, indent=2))
    assert not (missing or extra or mismatched), "Checkpoint loading is incomplete"
    model.to("cuda")
    if args.mode == "cf-csp":
        from sample import SampleDataset, diffusion
        loader = DataLoader(SampleDataset("Na4Cl4", 2, {}), batch_size=2)
        with torch.no_grad():
            endpoint = diffusion(loader, model, return_traj=False, N=100, step_lr=0.01,
                                 anneal_coords=True, anneal_slope=5)
    else:
        from generation import SampleDataset, diffusion
        loader = DataLoader(SampleDataset("mp_20", 2, {}), batch_size=2)
        with torch.no_grad():
            endpoint = diffusion(loader, model, N=100, step_lr=0.01)
    frac, species, lattices, lengths, angles, counts = endpoint[:6]
    torch.save(dict(frac_coords=frac, atom_types=species, lattices=lattices,
                    lengths=lengths, angles=angles, num_atoms=counts), args.output / "endpoints.pt")
    arrays = get_crystals_list(frac, species, lengths, angles, counts)
    structures = [get_pymatgen(row) for row in arrays]

assert len(structures) == 2, f"Expected 2 structures, got {len(structures)}"
rows = []
for i, structure in enumerate(structures):
    assert isinstance(structure, Structure) and len(structure) > 0
    assert np.isfinite(structure.lattice.matrix).all() and structure.volume > 0
    assert np.isfinite(structure.frac_coords).all()
    composition = structure.composition.get_el_amt_dict()
    if args.mode == "mg-chemical":
        assert set(composition) == {"Li", "O"}, composition
    if args.mode == "cf-csp":
        assert composition == {"Na": 4, "Cl": 4}, composition
    path = args.output / f"structure-{i:02d}.cif"
    structure.to(filename=str(path))
    reread = Structure.from_file(path, primitive=False)
    assert reread.composition == structure.composition and len(reread) == len(structure)
    # CIF stores cell parameters, not an absolute Cartesian orientation.
    assert np.allclose(reread.lattice.metric_tensor, structure.lattice.metric_tensor, atol=1e-4)
    # Pymatgen's CIF parser sorts sites: compare periodic sites with species,
    # allowing this file-format permutation rather than requiring equal indices.
    from scipy.optimize import linear_sum_assignment
    delta = reread.frac_coords[:, None, :] - structure.frac_coords[None, :, :]
    costs = np.linalg.norm(delta - np.round(delta), axis=-1)
    same_species = np.array([[a.species == b.species for b in structure] for a in reread])
    left, right = linear_sum_assignment(np.where(same_species, costs, 1e9))
    assert same_species[left, right].all() and (costs[left, right] < 1e-5).all()
    rows.append(dict(file=str(path), formula=structure.formula, composition=composition,
                     num_atoms=len(structure), volume=structure.volume,
                     lengths=list(structure.lattice.abc), angles=list(structure.lattice.angles),
                     minimum_distance=(float(np.min(structure.distance_matrix + np.eye(len(structure)) * 1e9))
                                       if len(structure) > 1 else None)))
info.update(structures=rows, actual=len(rows), seconds=time.monotonic() - started,
            peak_cuda_bytes=torch.cuda.max_memory_allocated())
(args.output / "result.json").write_text(json.dumps(info, indent=2))
print(json.dumps(info, indent=2))
