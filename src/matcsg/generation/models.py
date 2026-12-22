"""Pinned model identities, supported target tuples and checkpoint verification."""

from pathlib import Path

# Tuples are ordered like the input columns. A tuple is one trained condition set.
MODELS = {
    "mattergen": {
        "mattergen_base": ("unconditional", ()),
        "mp_20_base": ("unconditional", ()),
        "chemical_system": ("chemical_system", ("elements",)),
        "space_group": ("property", ("space_group",)),
        "dft_band_gap": ("property", ("dft_band_gap",)),
        "dft_mag_density": ("property", ("dft_mag_density",)),
        "ml_bulk_modulus": ("property", ("ml_bulk_modulus",)),
        "chemical_system_energy_above_hull": ("property", ("elements", "energy_above_hull")),
        "dft_mag_density_hhi_score": ("property", ("dft_mag_density", "hhi_score")),
    },
    "crystalflow": {
        "CSP-mp-20": ("formula", ("formula",)),
        "DNG-mp-20": ("unconditional", ()),
        "CSP-mp-calypso-60": ("property", ("formula", "pressure")),
        "DNG-mp-20-Ef": ("property", ("formation_energy_per_atom",)),
    },
}

# Git LFS object ids at the MatterGen pin and SHA-256 of the four release checkpoints.
CHECKPOINTS = {
    "mattergen_base": "81668ee12afc1ee1b037f362420730de3460bfd2d36e547585fdcb911a3dfdef",
    "mp_20_base": "ffb80e4425a6f99f479a67b8cd111885d45117234e8947ff77eb3a55df420b9a",
    "chemical_system": "4ad21d977c2b776a31c92498c4d1c88d3e1e286deeb941e997af8e082310b80e",
    "space_group": "1b6ab06739f4319d75f4a19960840ec3c8d3d32ee842c996876ef9d8b188e4bb",
    "dft_band_gap": "864ebbfd360e0a8287287d290a552da6b6bd92d67418a6a40be419ed3acd5e7e",
    "dft_mag_density": "01dd3e86805165412e0810e2a77a4756f8e1020f3ff2707c74af0a3f88a1bb8e",
    "ml_bulk_modulus": "67f7f5e28695776ed285a293b30160f8b546063cbac4a763a36f6ca3f6242db6",
    "chemical_system_energy_above_hull": "50d4a51b109b178db98de82849d0ad14397b663526b2387caee3a643f27e326a",
    "dft_mag_density_hhi_score": "98a4f2f9263b013d7d94a04c08e6928f90933d5f02c75f9b58c12609dddef016",
    "CSP-mp-20": "b08366eb04d47698da7ea09dbccb1c4a1304a4c3f506fdc1d8c294910ade6dc2",
    "DNG-mp-20": "abd359240252e6b2fe1740f006b6d80ee6df2f4b11a60f7030f4c9a75f617780",
    "CSP-mp-calypso-60": "6371dd8a0e9dbd5d668635a37af26f0660b2375f58b309ee536e8a188776d54b",
    "DNG-mp-20-Ef": "d43fa17b43adeb42a81719b2d3c7463a59f0107044269a5fbfad5c2be7d881a4",
}


# Pinned config and scaler files also control native deserialization and target normalization.
MODEL_FILES = {
    "chemical_system": {
        "config.yaml": "518a07b6c659ef746fcd9a72884909365b6ad52683d99b1a037883a3e9f2ce96",
    },
    "chemical_system_energy_above_hull": {
        "config.yaml": "ac00a6a5e988a5ce9ea911a4bd9ea74870ce01eb905bc72c16f3d3e113566d24",
    },
    "dft_band_gap": {
        "config.yaml": "67bd422aeb419fb9a13176c141ec418fe4bb75020d019b17a7c32186acb932d5",
    },
    "dft_mag_density": {
        "config.yaml": "8f6b44d0775229e689148b86fbe08b1f82991c59af8bf1606a775168d54bce28",
    },
    "dft_mag_density_hhi_score": {
        "config.yaml": "86b06dab5e502a5d45067ea86c08d97c8c39a2cb0515f52d6c82dbd0501ea53d",
    },
    "mattergen_base": {
        "config.yaml": "08a847bc4728574e75accc8185587201b27aa30d79526e5a560d34348c62e74e",
    },
    "ml_bulk_modulus": {
        "config.yaml": "51f100d2fbbf609bb197598477f6324adcc9b942efbd91eb056dcb4335762c67",
    },
    "mp_20_base": {
        "config.yaml": "2dcedde3dd4b379b4edc995a046bdc3e859ec2bc07bf83d35c09d6cb90b0197e",
    },
    "space_group": {
        "config.yaml": "239eac4d8a912667cf95ca4755033b06d47a3952acc008560da43c91819e6108",
    },
    "CSP-mp-20": {
        "hparams.yaml": "1be9aa0c4d1bde9caf5ed8d76f4ff3760c667ba2bfa29d6c5d6bba01c3bc0a1b",
        "lattice_scaler.pt": "baad2a8f6e8086a47c612e7a16cd0f10ea987c5fdd6309eda52cfa51a0f9d289",
        "prop_scaler.pt": "7f2725921427bd0d996199756ba5ff01be6cb5aeb60f8fb143f037a31f88f7ee",
        "prop_scalers.pt": "a10252190bc3b47559a63fb581054049e41827a14ce83cfcd8ff83b4c2b2963b",
    },
    "CSP-mp-calypso-60": {
        "hparams.yaml": "cbba1e023de2d642620357cc14696e7dcab7893f5e3b7ae63b4ed5e9cbcaf553",
        "lattice_scaler.pt": "d40e443ce99b2b23b3a3e504270820b588724f2cc6b099d3f03f6f65802a7c5e",
        "prop_scaler.pt": "c56a59eb026d413752f6b3e687d8ca3f1fb61a21123c5528bb57b6fb20336de6",
        "prop_scalers.pt": "2e96f5e1a2fe83b706a98e731bac9532e23a02513af8e89ec3365dabf491e600",
    },
    "DNG-mp-20-Ef": {
        "hparams.yaml": "c3ec1eb9bf863b4806a6dd74c4962794ca4d44dc06a50c4eeae94c434beaaebd",
        "lattice_scaler.pt": "585fdb74070038c00b985081a0d0f340886a5427493bfc9662caa88ebca14b6a",
        "prop_scaler.pt": "305198065ea0f36fa0182158f15152a75c2fdfe4c170aa3a0ab5e5a9f7a29e06",
        "prop_scalers.pt": "da30db08407fd5fc68858c2bf5100bafeb96500d24bbf23d42fd26097dba596e",
    },
    "DNG-mp-20": {
        "hparams.yaml": "a289445d6848f51d28dd394cbcc05f100c37327b67ffdeb5060931a7bccd9135",
        "lattice_scaler.pt": "baad2a8f6e8086a47c612e7a16cd0f10ea987c5fdd6309eda52cfa51a0f9d289",
        "prop_scaler.pt": "7f2725921427bd0d996199756ba5ff01be6cb5aeb60f8fb143f037a31f88f7ee",
        "prop_scalers.pt": "a10252190bc3b47559a63fb581054049e41827a14ce83cfcd8ff83b4c2b2963b",
    },
}


def verify_model_files(config: dict, hashes: dict[str, str]) -> None:
    """Verify the checkpoint and auxiliary assets from the planner's single hashing pass."""
    name = config["model_id"]
    root = Path(config["model_dir"])
    checkpoints = [value for key, value in hashes.items() if key.endswith(".ckpt") and Path(key).is_relative_to(root)]
    if checkpoints != [CHECKPOINTS[name]]:
        raise ValueError(f"Checkpoint SHA-256 does not match {name}")
    for filename, expected in MODEL_FILES[name].items():
        if hashes.get(str(root / filename)) != expected:
            raise ValueError(f"{filename} SHA-256 does not match {name}")


def profile_model(name: str, mode: str, model_dir: str | Path) -> str:
    """Identify models without importing ML libraries or executing a registered interpreter."""
    model = Path(model_dir).name
    if name == "crystalflow" and model not in MODELS[name]:
        # Existing CSP and DNG registrations can use custom directory names.
        model = {"formula": "CSP-mp-20", "unconditional": "DNG-mp-20"}.get(mode, model)
    if model not in MODELS[name] or MODELS[name][model][0] != mode:
        raise ValueError(f"{name} checkpoint {model!r} and mode {mode!r} do not match")
    return model


def check_conditions(name: str, model: str, mode: str, conditions: dict) -> None:
    """Reject every missing, additional or incompatible target before preparing a run."""
    required_mode, keys = MODELS[name][model]
    if mode != required_mode or set(conditions) != set(keys):
        expected = ", ".join(keys) or "no conditions"
        raise ValueError(f"{name} checkpoint {model} requires {required_mode} mode with {expected}")
