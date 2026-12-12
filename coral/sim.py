"""Simulation entry points for Coral Protocol.

The implementation lives in :mod:`coral.core`; this module re-exports it
so callers can use either ``coral.core`` or ``coral.sim``, and adds a
small ``run_all`` helper for sweeps (used by benchmarks). Simulation
only -- numbers measure the mechanism, not real reefs or real systems.
"""

from .core import POLICIES, SCENARIOS, generate_trace, run_simulation

__all__ = ["POLICIES", "SCENARIOS", "generate_trace", "run_simulation", "run_all"]


def run_all(seed=42):
    """Run every policy x scenario at one seed.

    Returns a dict ``{(policy, scenario): result}`` where each result is
    the dict from :func:`coral.core.run_simulation` (including history).
    """
    return {
        (policy, scenario): run_simulation(policy, scenario, seed=seed)
        for scenario in SCENARIOS
        for policy in POLICIES
    }
