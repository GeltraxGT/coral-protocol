#!/usr/bin/env python3
"""Benchmark for Coral Protocol (simulation).

Runs every policy x every scenario x at least five seeds through the core
simulation (``coral.sim.run_simulation``) and writes per-scenario/policy
means to ``bench/results.json``.

Honesty rule (CONTRACT.md / SPEC.md section 8): if the core is absent this
script refuses -- exit code 2, a clear message, and nothing written. It
never fabricates numbers. A pre-existing results file is left untouched on
refusal, and results are only replaced after a complete successful run.

Exit codes: 0 success, 2 usage error or refusal, 1 unexpected error.
Python stdlib only.
"""

import argparse
import json
import os
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "bench" / "results.json"
DEFAULT_SEEDS = (11, 22, 33, 44, 55)

# Fallbacks from CONTRACT.md, used only if the core does not export the
# constants. run_simulation itself is never faked.
_FALLBACK_POLICIES = ("coral", "monolith", "microservices")
_FALLBACK_SCENARIOS = (
    "calm_growth",
    "heatwave",
    "storm",
    "heat_and_storm",
    "volatile",
)

# Numeric result keys averaged across seeds. recovery_ticks is special:
# None means "never recovered" and is counted, not averaged as zero.
_MEAN_KEYS = (
    "availability",
    "served",
    "demand",
    "mean_capacity",
    "final_capacity",
    "peak_capacity",
    "total_cost",
    "cost_per_served",
    "min_health",
    "final_health",
    "bleach_ticks",
)


class CoreAbsentError(RuntimeError):
    """The core simulation (Slice A) is not present in this checkout."""


def load_core():
    """Return (run_simulation, policies, scenarios) from the real core.

    Raises CoreAbsentError if the coral package / coral.sim module is not
    present. Any other import failure propagates: a broken core is an
    error (exit 1), not a refusal.
    """
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        from coral.sim import run_simulation
    except ModuleNotFoundError as exc:
        if exc.name == "coral" or (exc.name or "").startswith("coral."):
            raise CoreAbsentError(
                "core simulation absent: coral.sim.run_simulation not found "
                "in this checkout (Slice A not merged?). Refusing to "
                "fabricate benchmark results; nothing written."
            ) from exc
        raise

    policies = _FALLBACK_POLICIES
    scenarios = _FALLBACK_SCENARIOS
    for module_name in ("coral.sim", "coral.core"):
        try:
            module = __import__(module_name, fromlist=["POLICIES", "SCENARIOS"])
        except ModuleNotFoundError as exc:
            if exc.name == "coral" or (exc.name or "").startswith("coral."):
                continue
            raise
        found_policies = getattr(module, "POLICIES", None)
        if found_policies:
            policies = tuple(found_policies)
        found_scenarios = getattr(module, "SCENARIOS", None)
        if found_scenarios:
            # SCENARIOS is a dict name -> scenario per contract; accept a
            # plain iterable of names too.
            scenarios = tuple(found_scenarios)
        if found_policies and found_scenarios:
            break
    return run_simulation, policies, scenarios


def _summarise(runs):
    """Means over runs for one (scenario, policy) cell."""
    summary = {"runs": len(runs)}
    for key in _MEAN_KEYS:
        values = [run[key] for run in runs if isinstance(run.get(key), (int, float))]
        summary[key] = statistics.fmean(values) if values else None
    recovered = [
        run["recovery_ticks"]
        for run in runs
        if isinstance(run.get("recovery_ticks"), (int, float))
    ]
    summary["recovery_ticks"] = statistics.fmean(recovered) if recovered else None
    summary["recovered_runs"] = len(recovered)
    summary["unrecovered_runs"] = len(runs) - len(recovered)
    return summary


def run_benchmark(run_simulation, policies, scenarios, seeds):
    """Run all policies x scenarios x seeds; return the results payload."""
    seeds = list(seeds)
    if len(seeds) < 5:
        raise ValueError("benchmark requires at least 5 seeds")
    results = {}
    for scenario in scenarios:
        results[scenario] = {}
        for policy in policies:
            runs = [
                run_simulation(policy, scenario, seed=seed) for seed in seeds
            ]
            results[scenario][policy] = _summarise(runs)
    return {
        "simulation": True,
        "label": (
            "Coral Protocol simulation benchmark. Numbers measure the "
            "simulated mechanism, not real reefs or real systems."
        ),
        "generated_by": "bench/bench.py via coral.sim.run_simulation",
        "seeds": seeds,
        "policies": list(policies),
        "scenarios": list(scenarios),
        "means": results,
    }


def _write_results(payload, output):
    """Write results atomically: temp file in same dir, then replace."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, output)


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="bench.py",
        description=(
            "Coral Protocol simulation benchmark: all policies x scenarios "
            "x >=5 seeds, means written to bench/results.json. Refuses "
            "(exit 2, writes nothing) if the core simulation is absent."
        ),
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT),
        help="where to write results JSON (default: bench/results.json)",
    )
    parser.add_argument(
        "--seeds",
        default=",".join(str(s) for s in DEFAULT_SEEDS),
        help="comma-separated seeds, at least 5 (default: %(default)s)",
    )
    return parser.parse_args(argv)


def main(argv=None, _loader=None):
    """Entry point. _loader is injectable for tests; default loads core."""
    try:
        args = _parse_args(argv)
    except SystemExit as exc:  # argparse: --help (0) or usage error (2)
        return int(exc.code or 0)
    try:
        seeds = [int(part) for part in str(args.seeds).split(",") if part.strip()]
    except ValueError:
        print("error: --seeds must be comma-separated integers", file=sys.stderr)
        return 2
    if len(seeds) < 5:
        print("error: benchmark requires at least 5 seeds", file=sys.stderr)
        return 2

    loader = _loader if _loader is not None else load_core
    try:
        run_simulation, policies, scenarios = loader()
    except CoreAbsentError as exc:
        print(f"refusal: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # broken core: an error, not a refusal
        print(f"error: could not load core simulation: {exc}", file=sys.stderr)
        return 1

    try:
        payload = run_benchmark(run_simulation, policies, scenarios, seeds)
    except ValueError as exc:
        print(f"error: benchmark run rejected: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: benchmark run failed: {exc}", file=sys.stderr)
        return 1

    try:
        _write_results(payload, args.output)
    except OSError as exc:
        print(f"error: could not write results: {exc}", file=sys.stderr)
        return 1

    print("Coral Protocol simulation benchmark (not real reefs/systems)")
    print(
        f"policies={list(policies)} scenarios={list(scenarios)} seeds={seeds}"
    )
    def fmt(value, digits=3):
        return f"{value:.{digits}f}" if isinstance(value, (int, float)) else "n/a"

    for scenario in scenarios:
        for policy in policies:
            cell = payload["means"][scenario][policy]
            print(
                f"  {scenario:16s} {policy:15s} "
                f"availability={fmt(cell['availability'])} "
                f"cost_per_served={fmt(cell['cost_per_served'])} "
                f"min_health={fmt(cell['min_health'])} "
                f"bleach_ticks={fmt(cell['bleach_ticks'], 1)} "
                f"recovered={cell['recovered_runs']}/{cell['runs']}"
            )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
