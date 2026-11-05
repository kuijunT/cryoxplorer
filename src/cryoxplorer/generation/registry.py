"""One lazy mapping for currently supported candidate generators."""


def _airss(formula, template, workdir):
    from cryoxplorer.generation.airss import prepare_seed

    return prepare_seed(formula, template, workdir)


GENERATORS = {"airss": _airss}


def prepare_generator(name, formula, template, workdir):
    if name not in GENERATORS:
        raise ValueError(f"Unknown generator: {name}")
    return GENERATORS[name](formula, template, workdir)
