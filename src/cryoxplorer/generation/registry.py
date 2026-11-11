"""Lazy algorithm preparation: AIRSS seeds or finite, ordered candidate CELL files."""


def _airss(formula, template, workdir, config, num_structures=None):
    from cryoxplorer.generation.airss import prepare_seed

    return {"kind": "seed", "seed": prepare_seed(formula, template, workdir)}


def _tcsp(formula, template, workdir, config, num_structures=None):
    from cryoxplorer.generation.tcsp.preparation import prepare

    return prepare(formula, template, workdir, config, num_structures)


GENERATORS = {"airss": _airss, "tcsp": _tcsp}
GENERATOR_KINDS = {"airss": "seed", "tcsp": "candidates"}


def prepare_generator(name, formula, template, workdir, config=None, *, num_structures=None):
    if name not in GENERATORS:
        raise ValueError(f"Unknown generator: {name}")
    return GENERATORS[name](formula, template, workdir, config or {}, num_structures)


def generator_assets(name, config):
    if name == "tcsp":
        from cryoxplorer.generation.tcsp.preparation import resource_hashes

        return resource_hashes(config)
    return {}
