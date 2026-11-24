"""CPU checkpoint/config audit only; no forward pass or generation."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("project", choices=["mattergen", "crystalflow"])
parser.add_argument("model", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
os.environ["CUDA_VISIBLE_DEVICES"] = ""
started = time.monotonic()
import numpy as np
import torch

torch.set_num_threads(1)
assert not torch.cuda.is_available()
if args.project == "mattergen":
    from mattergen.common.utils.data_classes import MatterGenCheckpointInfo
    from mattergen.common.utils.eval_utils import load_model_diffusion
    info = MatterGenCheckpointInfo(model_path=str(args.model.resolve()), strict_checkpoint_loading=True)
    model = load_model_diffusion(info)
    audit = dict(checkpoint=info.checkpoint_path, strict=True,
                 state_tensors=len(model.state_dict()), device=str(next(model.parameters()).device))
else:
    source = Path("/home/taokuijun/packages/crystalflow")
    os.environ["PROJECT_ROOT"] = str(source)
    sys.path.insert(0, str(source / "scripts"))
    from eval_utils import load_model
    model, _, cfg = load_model(args.model.resolve(), load_data=False)
    ckpts = list(args.model.glob("*.ckpt"))
    assert len(ckpts) == 1
    state = torch.load(ckpts[0], map_location="cpu")["state_dict"]
    actual = model.state_dict()
    missing, extra = sorted(set(actual) - set(state)), sorted(set(state) - set(actual))
    mismatch = [key for key in set(actual) & set(state)
                if actual[key].shape != state[key].shape or not torch.equal(actual[key], state[key])]
    audit = dict(checkpoint=str(ckpts[0]), pred_type=model.pred_type,
                 missing=missing, extra=extra, mismatched=mismatch, scalers={})
    for filename, attribute in (("lattice_scaler.pt", "lattice_scaler"),
                                ("prop_scalers.pt", "scalers"), ("prop_scaler.pt", "scaler")):
        scaler = getattr(model, attribute, None)
        assert scaler is not None, f"Scaler not loaded: {filename}"
        objects = scaler if isinstance(scaler, (tuple, list)) else [scaler]
        details = []
        for obj in objects:
            fields = {}
            for key, value in vars(obj).items():
                if isinstance(value, (np.ndarray, torch.Tensor, int, float)):
                    array = np.asarray(value)
                    fields[key] = dict(shape=list(array.shape), finite=bool(np.isfinite(array).all()))
                    assert fields[key]["finite"], (filename, key)
            details.append(dict(type=type(obj).__name__, fields=fields))
        audit["scalers"][attribute] = details
    args.output.write_text(json.dumps(audit, indent=2))
    assert not (missing or extra or mismatch), "Unexplained checkpoint incompatibility"
    assert bool(model.pred_type) == args.model.name.startswith("DNG")
audit.update(project=args.project, model=str(args.model.resolve()), python=sys.version,
             seconds=time.monotonic() - started, inference_executed=False)
args.output.write_text(json.dumps(audit, indent=2))
print(json.dumps(audit, indent=2))
