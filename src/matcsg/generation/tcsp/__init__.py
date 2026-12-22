"""TCSP scientific generation and optional CELL export; dependencies are loaded only on selection."""

from matcsg.generation.tcsp.core import TCSPGenerator, TCSPResources
from matcsg.generation.tcsp.export import export_candidates

__all__ = ["TCSPGenerator", "TCSPResources", "export_candidates"]
