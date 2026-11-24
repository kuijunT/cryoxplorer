"""Import/version checks only: no model inference, network access or allocation."""
import importlib
import importlib.metadata
import json
import sys

versions = {}
for name in ("torch", "torchvision", "torchaudio", "torch-geometric", "torch-scatter", "torch-sparse",
             "torch-cluster", "pyg-lib", "numpy", "pymatgen", "ase", "lightning", "pytorch-lightning",
             "hydra-core", "mattergen", "diffcsp", "smact", "chemparse", "finetuning-scheduler"):
    try:
        versions[name] = importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        versions[name] = None
imports = {}
for name in ("torch", "torch_geometric", "torch_scatter", "torch_sparse", "torch_cluster",
             "pymatgen.core", "hydra", "ase"):
    try:
        module = importlib.import_module(name)
        imports[name] = dict(ok=True, file=getattr(module, "__file__", None))
    except Exception as error:
        imports[name] = dict(ok=False, error=f"{type(error).__name__}: {error}")
result = dict(executable=sys.executable, python=sys.version, versions=versions, imports=imports)
try:
    import torch
    result["torch_cuda_build"] = torch.version.cuda
    # Do not probe a GPU or run a forward pass on the login node.
except Exception:
    pass
print(json.dumps(result, indent=2))
sys.exit(0 if all(row["ok"] for row in imports.values()) else 1)
