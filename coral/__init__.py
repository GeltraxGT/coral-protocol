"""Coral Protocol: reef accretion architecture, as a simulation.

Simulation only -- numbers measure the mechanism, not real reefs or
real systems. See CONTRACT.md and coral/core.py for the model.
"""

from .core import POLICIES, SCENARIOS, generate_trace, run_simulation

__all__ = ["POLICIES", "SCENARIOS", "generate_trace", "run_simulation"]
