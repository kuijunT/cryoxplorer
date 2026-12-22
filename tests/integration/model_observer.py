"""Optional read-only hooks in disposable external Python environments for real GPU checks."""

import json
import sys
from pathlib import Path


def observe(request_path):
    """Capture the first conditional forward pass without changing tensors or sampling."""
    request = json.loads(request_path.read_text())
    task = request["task"]
    if task is None or task["generation_mode"] not in {"chemical_system", "property"}:
        return

    import torch

    expected = set(task["conditions"]) - {"formula"}
    if "elements" in expected:
        expected.remove("elements")
        expected.add("chemical_system")
    observed = {}

    def serial(value):
        return value.detach().cpu().flatten().tolist() if isinstance(value, torch.Tensor) else value

    def capture(name, values):
        observed[name] = values
        if expected == observed.keys():
            (request_path.parent / "observed-targets.json").write_text(json.dumps(observed, allow_nan=False))
            for handle in handles:
                handle.remove()

    def inspect(module, args):
        if type(module).__name__ == "MultiEmbedding" and hasattr(module, "sub_emb_dict"):
            for name in module.cond_keys:

                def read_input(layer, inputs, key=name):
                    capture(key, {"scaled": serial(inputs[0])})

                module.sub_emb_dict[name].register_forward_pre_hook(read_input)

    # MatterGen calls PropertyEmbedding.forward directly, bypassing a hook on the parent.
    # Hook its scaler to see the real tensor before and after normalization.
    def attach(module, name, child):
        if type(module).__name__ != "PropertyEmbedding" or name != "scaler":
            return

        def read_scaled(scaler, inputs, output):
            values = {"raw": serial(inputs[0]), "scaled": serial(output)}
            if hasattr(scaler, "means"):
                values.update(mean=scaler.means.item(), std=scaler.stds.item(), log10=scaler.log10_transform)
            capture(module.name, values)
            hook.remove()

        hook = child.register_forward_hook(read_scaled)

    hooks = torch.nn.modules.module
    if request["config"].get("predict_types") is not None:
        handles = [hooks.register_module_forward_pre_hook(inspect)]
    else:
        handles = [hooks.register_module_module_registration_hook(attach)]


if len(sys.argv) == 2 and Path(sys.argv[0]).name == "bridge.py" and Path(sys.argv[1]).name == "bridge-request.json":
    observe(Path(sys.argv[1]))
