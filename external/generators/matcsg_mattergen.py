"""Pinned MatterGen native API; unrelaxed endpoints only."""

import shutil
from zipfile import ZipFile

from matcsg_cells import export, verify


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
        limit = key.replace("_snr", "_max_step_size")
        if limit in config:
            value = config[limit]
            if type(value) not in (float, int) or not 0 < value <= sys.float_info.max:
                raise ValueError(f"{limit} must be positive and finite")
            overrides.append(f"sampler_partial.corrector_partials.{path}.max_step_size={float(value)}")
    return overrides


def _save_trajectories(output, directory, start, count):
    """Copy the expected native EXTXYZ entries, numbering samples across remainder batches."""
    directory.mkdir(exist_ok=True)
    with ZipFile(output / "generated_trajectories.zip") as archive:
        if len(archive.infolist()) != count:
            raise ValueError("Unexpected MatterGen trajectory count")
        for index in range(count):
            path = directory / f"sample-{start + index:06d}.extxyz"
            with archive.open(f"gen_{index}.extxyz") as source, path.open("xb") as target:
                shutil.copyfileobj(source, target)
    (output / "generated_trajectories.zip").unlink()


def prepare_task(request, template, workdir, config, num_structures=None):
    """Send only the prevalidated target set to MatterGen and export unrelaxed endpoints."""
    verify(config, __file__, "mattergen")
    from mattergen.scripts.generate import main

    total = 1 if num_structures is None else num_structures
    batch = config["sampling_batch_size"]
    rows = []
    kwargs = {}
    record = config.get("record_trajectories", False)
    if request["generation_mode"] in {"chemical_system", "property"}:
        properties = dict(request["conditions"])
        if "elements" in properties:
            properties["chemical_system"] = "-".join(properties.pop("elements"))
        kwargs = {
            "properties_to_condition_on": properties,
            "diffusion_guidance_factor": config["diffusion_guidance_factor"],
        }
    full, rest = divmod(total, batch)
    for index, (size, batches) in enumerate([(batch, full), (rest, 1)]):
        if not size or not batches:
            continue
        output = workdir / f"native-{index}"
        start = len(rows) + 1
        rows.extend(
            main(
                output_path=str(output),
                model_path=config["model_dir"],
                batch_size=size,
                num_batches=batches,
                seed=(config["seed"] + index) % 2**32,
                record_trajectories=record,
                sampling_config_overrides=_corrector_overrides(config),
                **kwargs,
            )
        )
        if record:
            _save_trajectories(output, workdir / "generation-trajectories", start, size * batches)
    if len(rows) != total:
        raise ValueError(f"MatterGen returned {len(rows)} endpoints for {total} requests")
    return export(rows, workdir, len(rows), [])
