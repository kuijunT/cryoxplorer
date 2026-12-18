"""Pinned MatterGen native API; unrelaxed endpoints only."""

from cryox_cells import export, verify


def _corrector_overrides(config):
    """Encode validated numeric controls using fixed paths in the pinned sampler."""
    import sys

    steps = config.get("n_steps_corrector", 1)
    if type(steps) is not int or steps < 0:
        raise ValueError("n_steps_corrector must be a nonnegative integer")
    overrides = [f"sampler_partial.n_steps_corrector={steps}"]
    for key, path, default in (("position_snr", "pos", 0.4), ("cell_snr", "cell", 0.2)):
        value = config.get(key, default)
        if type(value) not in (float, int) or not 0 < value <= sys.float_info.max:
            raise ValueError(f"{key} must be positive and finite")
        overrides.append(f"sampler_partial.corrector_partials.{path}.snr={float(value)}")
    return overrides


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
                sampling_config_overrides=_corrector_overrides(config),
                **kwargs,
            )
        )
    if len(rows) != total:
        raise ValueError(f"MatterGen returned {len(rows)} endpoints for {total} requests")
    return export(rows, workdir, len(rows), [])
