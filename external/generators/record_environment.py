"""Write an immutable dependency inventory in the selected upstream environment."""
from importlib.metadata import distributions
import json
from pathlib import Path
import sys

with Path(sys.argv[1]).open("x") as stream:
    json.dump({"versions": {item.metadata["Name"]: item.version for item in distributions()}}, stream, indent=2)
