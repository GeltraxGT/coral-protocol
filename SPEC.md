# Coral Protocol — Specification

```
Coral Protocol Working Notes        Category: Experimental (simulation)
Slice B specification               Not an IETF document
```

## Status of this document

This document is written in an RFC-like style for readability only. It is
**not an IETF RFC**, not an Internet Standard, not a product of any standards
body, and it requests no IANA actions. No wire format is defined and nothing
here is interoperable with anything.

Coral Protocol is a **simulation** of a capacity-management idea, modelled on
a coral reef. Every number produced by the accompanying code measures the
mechanism inside the simulation. Numbers say nothing about real reefs, and
nothing about any real production system. Constants are chosen, documented
in the core module, and deliberately simple; they are not fitted to data.

## Abstract

A service "accretes" capacity layer by layer: structural capacity grows
slowly and is expensive to replace. Symbiont helpers multiply the capacity of
the structure while conditions are good. Under heat stress the reef
"bleaches": it sheds its symbionts, sacrificing capacity to protect the
health of the core structure. Storms break structure outright; afterwards
the reef regrows from whatever skeleton survived, faster than a cold start
but never instantly. Two baselines are modelled for comparison: a monolith
(one big block: efficient, brittle) and microservices (many small units:
elastic, but paying a coordination cost that grows with unit count).

The point of the model is the trade-off, not a winner. Coral is expected to
lose somewhere — slow growth in calm conditions, capacity surrendered while
bleached — and those losses must be reported, not tuned away.

## 1. Terminology

- **Layer**: one unit of structural capacity. Layers are slow to add
  (accretion is rate-limited) and are lost in storms.
- **Skeleton**: the layers that survive an event. Surviving skeleton is what
  makes regrowth faster than a cold start.
- **Symbiont**: a helper that multiplies the effective capacity of existing
  layers while present. Symbionts are cheap relative to layers and fragile
  under heat. The symbiont state is reported as a fraction in `[0, 1]`.
- **Heat**: an exogenous stress signal (load, temperature, dependency
  pressure — the simulation does not care). Above a threshold, heat damages
  health if symbionts are retained.
- **Bleaching**: the deliberate shedding of symbionts under heat, trading
  capacity for health. A tick in which symbionts are shed (or held shed
  under heat) is a *bleach tick*.
- **Storm**: an exogenous breakage event that destroys a fraction of layers
  (and, for the baselines, damages the block or kills units).
- **Health**: a scalar in `[0, 1]`. Low health reduces effective capacity
  and slows repair; it is the thing bleaching protects.
- **Demand / served**: work offered per tick and work actually served.
  Availability over a run is `served / demand`.
- **Policy**: one of `coral`, `monolith`, `microservices`.
- **Scenario**: a named, deterministic stress profile. The contract set is
  `calm_growth`, `heatwave`, `storm`, `heat_and_storm`, and `volatile`.
  Each scenario defines a tick count, a demand curve, a heat window and
  level, and a storm tick and damage fraction.

## 2. Architecture overview

Each tick, in order:

1. The scenario produces demand, heat, and any storm event from the seeded
   trace. The trace is generated up front and is **identical across
   policies** for a given scenario and seed (see Section 8).
2. The policy adjusts structure: accretion adds layers (rate-limited),
   scaling steps resize the monolith, units join or leave the
   microservices fleet.
3. Symbionts are shed or regained according to the bleaching protocol
   (Section 4). Baselines have no symbionts.
4. Effective capacity is computed from structure, symbionts, and health;
   served work is `min(demand, capacity)`.
5. Health is updated: heat with symbionts retained, and sustained overload,
   damage health; cool, unloaded ticks let it recover.
6. Cost for the tick is charged (Section 6) and a history record is kept:
   tick, demand, capacity, served, health, symbiont fraction, layer/unit
   count, and cost.

## 3. Accretion

- Capacity grows by whole layers, at most a fixed number per tick. Coral
  therefore **cannot** respond to a demand spike in one tick; that slowness
  is the mechanism, not a bug.
- Accretion is demand-aware but conservative: layers are added when demand
  (or recent demand) exceeds what the current structure can serve, not in
  anticipation of demand that may never arrive.
- Layers have an upkeep cost every tick whether or not they serve work.
  Over-accretion is a real, visible expense in the cost model.
- A cold start begins from a small skeleton and accretes from there.
  Regrowth after a storm starts from the surviving skeleton and accretes
  faster per tick than a cold start (Section 5), because attachment points
  and structure already exist. Regrowth is still rate-limited: a reef that
  lost most of its layers takes many ticks to return, and availability
  during those ticks is honestly low.

## 4. Symbionts and the bleaching protocol

- While present, symbionts multiply effective capacity by a factor greater
  than one. They cost upkeep, less per unit of capacity than layers.
- **Bleaching trigger**: when heat rises above the bleach threshold,
  symbionts are shed. Shedding may be partial per tick, but the direction
  is unambiguous: sustained heat above threshold drives the symbiont
  fraction toward zero.
- **Why shed**: heat damages health chiefly when symbionts are retained —
  the helpers become a liability under stress. A bleached reef serves less
  work per tick but keeps its health, and therefore its ability to recover.
  A reef that refuses to bleach keeps capacity briefly and pays in health,
  which then suppresses capacity anyway and slows repair.
- **Recolonisation**: when heat falls back below the threshold, symbionts
  return slowly, at a bounded rate per tick. Capacity therefore recovers
  gradually after a heatwave, not the tick the heat ends.
- **Hysteresis**: implementations should avoid flapping — shedding and
  regaining symbionts on alternating ticks around the threshold wastes
  capacity and upkeep. A lower recolonisation threshold than the bleach
  threshold, or a minimum dwell time, is the expected guard. (The
  simulation's exact constants live in the core module.)
- Bleach ticks are counted and reported (`bleach_ticks`). Baselines report
  zero; they have nothing to shed.

## 5. Storms and regrowth

- A storm destroys a fraction of layers in one tick. The monolith takes
  damage to its single block (capacity and health together, slow repair);
  microservices lose a fraction of units and can replace them quickly at
  coordination cost.
- Coral's storm loss is structural: symbionts cannot multiply layers that
  no longer exist. If heat follows the storm (`heat_and_storm`), the reef
  must regrow and bleach at the same time, and availability will show it.
- Regrowth rate scales with surviving skeleton: more survivors, faster
  accretion, up to the normal accretion cap. Total destruction (no
  skeleton) falls back to cold-start rates. This asymmetry — survival is
  worth more than its raw capacity — is the core claim of the model and
  the thing benchmarks should test, not assume.

## 6. Cost model

- **Layers / block / units**: upkeep per structural unit per tick.
- **Symbionts**: upkeep proportional to symbiont fraction.
- **Coordination** (microservices): a per-unit cost that grows with unit
  count, so elasticity is never free and a large fleet pays for its own
  size. Coral and the monolith do not pay this term.
- **Repair / replacement**: restoring health or replacing lost structure
  costs; the monolith's repair is slow, microservice replacement is fast
  but re-incurs coordination cost.
- Reported aggregates: `total_cost` over the run and `cost_per_served`
  (`total_cost / served`). Cost per served punishes both idle overbuilding
  and capacity collapse; a policy can win availability and lose on cost,
  and both numbers must be printed.

## 7. Baselines

- **Monolith**: one block, cheap capacity per unit, scaling in slow steps,
  storm/heat damage hits the whole block, slow repair. Expected to win on
  cost in calm conditions and lose badly on breakage.
- **Microservices**: fast elastic scaling, partial failures instead of
  total ones, coordination cost growing with fleet size, and cascade risk
  under heat (failures and retries amplify load; the core module documents
  the exact model). Expected to win on responsiveness and lose on cost at
  scale.
- Baseline history reports symbionts consistently as `0.0` or `1.0`
  (core's documented choice) and the monolith reports one layer.

## 8. Measurement rules

These rules bind the benchmark (`bench/bench.py`), the CLI (`bin/coral`),
and any reported result:

1. **Identical trace**: for a given scenario and seed, every policy faces
   the same demand/heat/storm trace, generated up front and deep-copied
   per policy. No policy gets a kinder storm.
2. **Determinism**: the same policy, scenario, and seed always produce the
   same result. Unknown policy or scenario names raise `ValueError` in the
   core and are usage errors (exit 2) in the CLI.
3. **Coverage**: the benchmark runs all policies × all scenarios × at
   least five seeds and reports per-scenario/policy **means** in
   `bench/results.json`. Recovery time is averaged only over runs that
   recovered; runs that never recovered are counted, not silently dropped
   or averaged as zero.
4. **Definitions**: availability is served/demand over the whole run;
   `recovery_ticks` is ticks after the worst event until per-tick
   availability is at least 0.95 again, or `None` if that never happens;
   `bleach_ticks` counts ticks with symbionts shed (0 for baselines).
5. **No fabrication**: if the core simulation is absent, the benchmark and
   CLI refuse — exit code 2, a clear message, and **nothing written**. A
   `results.json` may only ever be produced by actually running the core.
   Stale results must not be presented as fresh ones.
6. **Honest losses**: where coral loses (calm growth, bleached capacity,
   cost), the loss is reported with the same prominence as any win.
   Constants are not re-tuned after seeing benchmark outcomes without
   saying so.
7. **Labelling**: every output — CLI, benchmark file, demo — is labelled
   as a simulation. Exit codes: 0 success, 2 usage error or refusal,
   1 unexpected error.

## 9. Abuse and security considerations

This is a simulation, but the mechanisms have obvious adversarial readings,
and a real system built this way would need answers to all of them:

- **Symbiont poisoning**: a compromised or malicious helper inflates
  reported capacity, serves wrong results, or damages health from inside
  the multiplier. Because symbionts multiply structure, a poisoned
  symbiont's blast radius is larger than its own size. Mitigations:
  cap the symbiont multiplier, isolate helpers so they cannot write to
  the skeleton, health-check helpers independently of the capacity they
  claim, and make bleaching able to shed a *specific* symbiont, not only
  all of them.
- **Fake heat signals**: an attacker who can forge or amplify the heat
  signal can force bleaching at will — a denial of service that the reef
  inflicts on itself, surrendering capacity with no real stress. This is
  the sharpest abuse in the design: the protective reflex is the weapon.
  Mitigations: authenticated, corroborated heat sources (median of
  independent sensors, never one reporter), hysteresis and a minimum
  dwell time so brief spikes cannot strip symbionts, a floor on how much
  capacity bleaching may surrender per unit time, and alarming when
  bleaching occurs without matching load or temperature evidence.
- **Accretion spam**: anything that can trigger layer growth can exhaust
  the budget — layers cost upkeep forever, and accretion is slow to undo.
  Demand inflation (fake work) is the obvious trigger. Mitigations:
  accretion quotas and rate limits per tenant/source, cost accounting
  charged to whoever caused growth, requiring sustained (not spiky)
  demand before accreting, and a de-accretion path for structure that
  stays idle.
- **Storm spoofing / false breakage reports**: forged damage reports
  could trigger needless regrowth spending or mask real loss. Structure
  inventory should be verified, not merely reported.
- **Benchmark gaming**: cherry-picked seeds, scenarios tuned to flatter
  coral, or quietly dropping non-recovering runs would manufacture the
  conclusion. Section 8 exists to forbid exactly this; seed sets and
  scenario definitions are fixed in code and visible in `results.json`.

## 10. Honest limits

- This is a toy model with hand-chosen constants. It demonstrates a
  trade-off shape (slow structure + fragile multiplier + protective
  shedding + skeleton regrowth); it does not validate that shape for any
  real system, and it says nothing about real coral.
- One reef, one demand stream: no multi-tenancy, no network, no partial
  partitions, no clock skew, no persistence, no wire protocol.
- Health is a single scalar; real damage is not. Heat and storms are
  exogenous and perfectly observed — Section 9 covers why that assumption
  is load-bearing.
- Baselines are caricatures too: real monoliths and real microservice
  fleets are both better and worse than modelled here, in different
  places.
- Where the benchmark shows coral losing, that is a result, not a defect
  to be hidden.

## 11. IANA considerations

None. This document is not an IETF publication and registers nothing.

## 12. References

None normative. The reef vocabulary (accretion, symbionts, bleaching,
storm breakage, regrowth from skeleton) is used as an analogy for the
mechanisms defined above; the definitions in Section 1 govern.
