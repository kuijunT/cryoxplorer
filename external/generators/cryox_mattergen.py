"""Pinned MatterGen native API; unrelaxed endpoints only."""

from cryox_cells import export, verify


def prepare_task(request, template, workdir, config, num_structures=None):
    verify(config, __file__, "mattergen")
    from mattergen.scripts.generate import main

    total = 1 if num_structures is None else num_structures
    batch = config["sampling_batch_size"]
    rows = []
    kwargs = {}
    if request["generation_mode"] == "chemical_system":
        kwargs = {
            "properties_to_condition_on": {"chemical_system": "-".join(request["conditions"]["elements"])},
            "diffusion_guidance_factor": config["diffusion_guidance_factor"],
        }
    full, rest = divmod(total, batch)
    for index, (size, batches) in enumerate([(batch, full), (rest, 1)]):
        if not size or not batches:
            continue
        rows.extend(
            main(
                output_path=str(workdir / f"native-{index}"),
                model_path=config["model_dir"],
                batch_size=size,
                num_batches=batches,
                seed=(config["seed"] + index) % 2**32,
                record_trajectories=False,
                **kwargs,
            )
        )
    if len(rows) != total:
        raise ValueError(f"MatterGen returned {len(rows)} endpoints for {total} requests")
    return export(rows, workdir, len(rows), [])
