"""Write an immutable dependency inventory in the selected upstream environment."""

import json
import sys
from importlib.metadata import distributions
from pathlib import Path

with Path(sys.argv[1]).open("x") as stream:
    json.dump({"versions": {item.metadata["Name"]: item.version for item in distributions()}}, stream, indent=2)
