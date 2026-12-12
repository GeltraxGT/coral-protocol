# Coral Protocol — binding contract

Crazy slate 7. GeltraxGT only. Python stdlib only. Simulation, labelled
everywhere; numbers measure the mechanism, not real reefs or real systems.

## Idea
Reef accretion architecture: a service accretes capacity layer by layer
(slow, structural), symbiont helpers multiply capacity while conditions are
good, bleaching sheds symbionts under heat stress to protect the core
(sacrificing capacity to survive), storms break structure, regrowth follows
from surviving skeleton. Baselines: monolith (one big block, efficient,
brittle) and microservices (many small units, elastic, coordination cost).

## Slice A — core (`coral/core.py`, `coral/sim.py`, `tests/test_core.py`)
- `POLICIES = ("coral", "monolith", "microservices")`
- `SCENARIOS`: dict name -> scenario with at least `calm_growth`, `heatwave`,
  `storm`, `heat_and_storm`, `volatile`. Each scenario defines ticks, demand
  curve parameters, heat window/level, storm tick/damage. Deterministic.
- `run_simulation(policy, scenario, seed=42) -> dict` where scenario is a
  name in SCENARIOS. Unknown policy/scenario raises ValueError.
- Identical seeded demand/stress trace across policies for a given
  scenario+seed (generate trace up front, deep-copy per policy).
- Result dict keys: `policy`, `scenario`, `seed`, `ticks`, `availability`
  (served/demand over run, 0..1), `served`, `demand`, `mean_capacity`,
  `final_capacity`, `peak_capacity`, `total_cost`, `cost_per_served`,
  `min_health`, `final_health`, `bleach_ticks` (ticks with symbionts shed;
  0 for baselines), `recovery_ticks` (ticks after worst event until
  availability-per-tick >= 0.95 again, or None), `history`.
- `history`: list per tick of dicts with `tick`, `demand`, `capacity`,
  `served`, `health` (0..1), `symbionts` (0..1 fraction present; baselines
  report 0.0 or 1.0 consistently — document choice), `layers` (structural
  units; monolith 1), `cost` (that tick).
- Coral mechanics must include: accretion (capacity grows by layers, rate
  limited), symbiont multiplier, bleaching (heat above threshold sheds
  symbionts, protecting health at capacity cost; symbionts return slowly
  when cool), storm breakage (fraction of layers lost), regrowth faster
  from surviving skeleton than cold start. Health damage when heat persists
  with symbionts retained / overload.
- Monolith: cheap capacity, slow scaling steps, storm/heat damage hits the
  whole block, slow repair. Microservices: fast elastic scaling, per-unit
  coordination cost growing with unit count, partial failures, cascade risk
  under heat (document model).
- No fabricated tuning: constants chosen and documented; honest losses
  expected somewhere (e.g. coral slow to grow in calm, bleaching loses
  capacity, microservices coordination cost).
- Tests: determinism, identical trace fairness, bleaching sheds+protects,
  storm damage+regrowth, unknown names raise, history length/keys, bounds.

## Slice B — SPEC + bench + CLI (`SPEC.md`, `bench/bench.py`, `bin/coral`, `tests/test_bench_cli.py`)
- `SPEC.md` RFC-style, explicitly not IETF: accretion, symbionts, bleaching
  protocol, storm/regrowth, cost model, abuse (symbiont poisoning, fake heat
  signals forcing bleaching, accretion spam), measurement rules, honest limits.
- `bench/bench.py`: runs all policies x scenarios x >=5 seeds via core,
  writes `bench/results.json` with per-scenario/policy means. If core is
  absent, refuses (exit 2, clear message) and writes nothing. Never fabricate.
- `bin/coral demo|bench|sim [--policy P] [--scenario S] [--seed N]`,
  exit 0 success / 2 usage-or-refusal / 1 error. Executable bit set.
- Tests must pass without core present (refusal paths) and with it.

## Slice C — demo (`web/`, `index.html`, `tests/test_demo.py`)
- Self-contained `web/index.html` (+ JS/CSS inline or sibling files), zero
  external resources. Reef canvas: layers accreting, symbiont colour,
  bleaching whitening under heat, storm breakage, regrowth. Policy toggle
  coral/monolith/microservices on same seeded trace, scenario buttons
  (calm/heatwave/storm), counters in words (availability, capacity, health,
  symbionts), status text not colour alone, loading state, keyboard +
  reduced-motion, honest "in-browser simulation" label.
- Root `index.html` redirects to `web/`. Favicon inline/data or file, no 404.
- Tests: files exist, no external URLs, label present, redirect present.

## Integration (coordinator)
Merge PRs only after green CI (Python 3.10+3.12). Real benchmark into
`bench/results.json`, screenshots/GIF via headless Chromium (unique port),
full README with honest losses, exec-bit fix if API push drops it, fresh-clone
verification, Pages 200. Real PRs/issues, no backdating, never credentials.
