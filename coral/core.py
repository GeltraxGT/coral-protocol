"""Coral Protocol core simulation (Slice A).

Simulation only: numbers measure the mechanism described in CONTRACT.md,
not real reefs or real systems. Python standard library only, fully
deterministic for a given (policy, scenario, seed).

Model summary
-------------
A seeded demand/stress *trace* (demand, heat, storm damage per tick) is
generated up front from the scenario parameters and the seed, then
deep-copied for whichever policy runs it, so every policy faces the
identical trace for a given scenario+seed.

Policies
--------
coral
    Capacity accretes layer by layer at a rate-limited pace (slow,
    structural). Symbiont helpers multiply structural capacity while
    present. Heat above ``HEAT_THRESHOLD`` triggers bleaching: symbionts
    are shed quickly, sacrificing the multiplier to protect core health;
    they return slowly once it cools. Storms break a fraction of layers;
    regrowth from a surviving skeleton is faster than cold-start
    accretion because the rate scales with the surviving fraction of the
    peak skeleton. Health is damaged by heat in proportion to the
    symbionts still retained, and by sustained overload.
monolith
    One big block (``layers`` is always 1, ``symbionts`` always 0.0).
    Cheapest capacity per unit, but scaling happens in slow steps on a
    fixed cadence, heat/storm damage hits the whole block, and repair
    is slow.
microservices
    Many small units (``layers`` reports the unit count, ``symbionts``
    always 0.0). Fast elastic scaling toward demand, but a per-tick
    coordination cost that grows with the square of the unit count.
    Heat causes partial failures with cascade risk: the failure rate
    grows with the fraction already failed (positive feedback), so a
    hot fleet degrades faster the more of it is down. Storms knock out
    a fraction of units, which elastic scaling replaces quickly.

Honest trade-offs baked into the constants: coral accretes too slowly
to track fast calm growth and loses its symbiont multiplier exactly
when heat arrives, so it should lose availability in ``calm_growth``
and ``heatwave``; microservices pay visibly for coordination at scale
(and autoscaling against cascade failures makes heat expensive);
the monolith is cheap and steady until a storm or heatwave damages
the single block, after which it recovers slowest.

Definitions: ``bleach_ticks`` counts ticks where coral symbionts are
materially shed (fraction < 0.95), whether shed by heat bleaching or
knocked off by a storm, including the slow-return period; baselines
always report 0. ``layers`` is structural units: coral layers
(fractional, accretion is continuous), 1 for the monolith, unit count
for microservices. ``symbionts`` is 0.0 for both baselines.
"""

import copy
import math
import random
import zlib

POLICIES = ("coral", "monolith", "microservices")

# Heat at/above this level stresses every policy; coral bleaches above it.
HEAT_THRESHOLD = 0.65
AMBIENT_HEAT = 0.25

# Each scenario: ticks, demand curve (base + growth*tick + sine + noise),
# heat window(s)/level, storm tick/damage. ``heat_windows`` is a list of
# [start, end) tick ranges at ``heat_level`` (ramped at the edges);
# ``storm_tick``/``storm_damage`` are None/0.0 when there is no storm.
SCENARIOS = {
    "calm_growth": {
        "ticks": 120,
        "base_demand": 60.0,
        "demand_growth": 1.2,
        "demand_amplitude": 4.0,
        "demand_period": 40.0,
        "noise": 2.0,
        "heat_windows": [],
        "heat_level": AMBIENT_HEAT,
        "storm_tick": None,
        "storm_damage": 0.0,
    },
    "heatwave": {
        "ticks": 120,
        "base_demand": 90.0,
        "demand_growth": 0.4,
        "demand_amplitude": 4.0,
        "demand_period": 40.0,
        "noise": 2.0,
        "heat_windows": [[40, 85]],
        "heat_level": 1.0,
        "storm_tick": None,
        "storm_damage": 0.0,
    },
    "storm": {
        "ticks": 120,
        "base_demand": 90.0,
        "demand_growth": 0.4,
        "demand_amplitude": 4.0,
        "demand_period": 40.0,
        "noise": 2.0,
        "heat_windows": [],
        "heat_level": AMBIENT_HEAT,
        "storm_tick": 60,
        "storm_damage": 0.45,
    },
    "heat_and_storm": {
        "ticks": 120,
        "base_demand": 90.0,
        "demand_growth": 0.4,
        "demand_amplitude": 4.0,
        "demand_period": 40.0,
        "noise": 2.0,
        "heat_windows": [[35, 80]],
        "heat_level": 0.95,
        "storm_tick": 65,
        "storm_damage": 0.40,
    },
    "volatile": {
        "ticks": 120,
        "base_demand": 95.0,
        "demand_growth": 0.25,
        "demand_amplitude": 32.0,
        "demand_period": 28.0,
        "noise": 9.0,
        "heat_windows": [[30, 45], [75, 92]],
        "heat_level": 0.9,
        "storm_tick": 58,
        "storm_damage": 0.30,
    },
}

# --- Coral constants -------------------------------------------------------
CORAL_START_LAYERS = 5.0
CORAL_LAYER_CAPACITY = 10.0       # structural capacity per layer
CORAL_SYMBIONT_BONUS = 0.6        # +60% capacity at full symbionts
CORAL_ACCRETION_RATE = 0.06       # layers/tick, cold/steady growth (slow)
CORAL_REGROWTH_BOOST = 2.2        # extra rate x surviving skeleton fraction
CORAL_BLEACH_RATE = 0.18          # symbiont fraction shed per hot tick
CORAL_SYMBIONT_RETURN = 0.03      # symbiont fraction regained per cool tick
CORAL_STORM_LAYER_LOSS = 0.85     # fraction of storm damage taken by layers
CORAL_LAYER_COST = 0.55           # maintenance per layer per tick
CORAL_SYMBIONT_COST = 0.35        # upkeep per layer at full symbionts
CORAL_ACCRETION_COST = 2.0        # one-off cost per layer accreted

# --- Monolith constants ----------------------------------------------------
MONOLITH_START_CAPACITY = 100.0
MONOLITH_STEP = 20.0              # capacity added per scaling step
MONOLITH_STEP_EVERY = 12          # ticks between scaling decisions
MONOLITH_BUILD_RATE = 2.0         # capacity/tick toward provisioned target
MONOLITH_REPAIR_RATE = 1.2        # capacity/tick repaired after damage
MONOLITH_UNIT_COST = 0.05         # cheapest capacity of the three
MONOLITH_STORM_LOSS = 1.0         # storm damage hits the whole block

# --- Microservices constants ----------------------------------------------
MICRO_START_UNITS = 8.0
MICRO_UNIT_CAPACITY = 12.0
MICRO_MAX_STEP = 3.0              # units added/removed per tick (elastic)
MICRO_UNIT_COST = 0.55            # per unit per tick
MICRO_COORDINATION_COST = 0.015   # x units^2 per tick (grows quadratically)
MICRO_UNIT_START_COST = 1.5       # one-off cost per unit started
MICRO_STORM_LOSS = 0.6            # distributed: only part of fleet is hit
MICRO_CASCADE_BASE = 0.015         # failure-fraction growth per hot tick
MICRO_CASCADE_FEEDBACK = 0.08     # extra growth x fraction already failed
MICRO_FAILURE_CAP = 0.50
MICRO_FAILURE_RECOVERY = 0.05     # failure fraction healed per cool tick


def _clamp(value, low, high):
    return max(low, min(high, value))


def generate_trace(scenario, seed=42):
    """Deterministic demand/stress trace for a scenario name + seed.

    Returns a list of per-tick dicts with ``tick``, ``demand``, ``heat``
    and ``storm_damage`` (non-zero only on the storm tick). The same
    scenario+seed always yields the identical trace, which is what makes
    cross-policy comparison fair.
    """
    if scenario not in SCENARIOS:
        raise ValueError(
            "unknown scenario %r (choose from %s)"
            % (scenario, ", ".join(sorted(SCENARIOS)))
        )
    spec = SCENARIOS[scenario]
    # Stable per-scenario stream: crc32, not hash() (which is salted).
    rng = random.Random(seed * 1000003 + zlib.crc32(scenario.encode()))
    trace = []
    for tick in range(spec["ticks"]):
        demand = (
            spec["base_demand"]
            + spec["demand_growth"] * tick
            + spec["demand_amplitude"]
            * math.sin(2.0 * math.pi * tick / spec["demand_period"])
            + rng.uniform(-spec["noise"], spec["noise"])
        )
        heat = AMBIENT_HEAT + rng.uniform(-0.03, 0.03)
        for start, end in spec["heat_windows"]:
            if start <= tick < end:
                # Ramp in/out over 5 ticks at each edge of the window.
                ramp = min(1.0, (tick - start + 1) / 5.0, (end - tick) / 5.0)
                level = AMBIENT_HEAT + (spec["heat_level"] - AMBIENT_HEAT) * ramp
                heat = max(heat, level + rng.uniform(-0.02, 0.02))
        storm_damage = (
            spec["storm_damage"] if tick == spec["storm_tick"] else 0.0
        )
        trace.append(
            {
                "tick": tick,
                "demand": max(10.0, demand),
                "heat": _clamp(heat, 0.0, 1.0),
                "storm_damage": storm_damage,
            }
        )
    return trace


def _health_factor(health):
    """Damaged cores still serve, at reduced effective capacity."""
    return 0.5 + 0.5 * health


def _overload_damage(demand, capacity):
    """Sustained overload (demand far above capacity) wears health down."""
    if capacity > 0 and demand > 1.3 * capacity:
        return 0.004
    return 0.0


def _run_coral(trace):
    layers = CORAL_START_LAYERS
    peak_layers = layers
    symbionts = 1.0
    health = 1.0
    bleach_ticks = 0
    history = []

    for point in trace:
        demand, heat, storm = point["demand"], point["heat"], point["storm_damage"]
        cost = 0.0

        # Storm breakage: a fraction of layers breaks; the surviving
        # skeleton (and remembered peak) is what regrowth builds on.
        if storm > 0:
            layers *= 1.0 - CORAL_STORM_LAYER_LOSS * storm
            symbionts *= 1.0 - 0.5 * storm
            health = _clamp(health - 0.25 * storm, 0.0, 1.0)

        # Bleaching: shed symbionts fast under heat, regain them slowly.
        if heat > HEAT_THRESHOLD:
            symbionts = _clamp(symbionts - CORAL_BLEACH_RATE, 0.0, 1.0)
        else:
            symbionts = _clamp(symbionts + CORAL_SYMBIONT_RETURN, 0.0, 1.0)
        if symbionts < 0.95:
            bleach_ticks += 1

        capacity = (
            layers
            * CORAL_LAYER_CAPACITY
            * (1.0 + CORAL_SYMBIONT_BONUS * symbionts)
            * _health_factor(health)
        )

        # Accretion: rate-limited layer growth when demand presses on
        # capacity. Regrowing toward a remembered peak skeleton is
        # faster than cold-start accretion, in proportion to how much
        # skeleton survived. Heat slows accretion.
        if demand > 0.9 * capacity and health > 0.2:
            rate = CORAL_ACCRETION_RATE
            if layers < 0.95 * peak_layers and peak_layers > 0:
                rate *= 1.0 + CORAL_REGROWTH_BOOST * (layers / peak_layers)
            if heat > HEAT_THRESHOLD:
                rate *= 0.5
            layers += rate
            cost += CORAL_ACCRETION_COST * rate
            peak_layers = max(peak_layers, layers)
            capacity = (
                layers
                * CORAL_LAYER_CAPACITY
                * (1.0 + CORAL_SYMBIONT_BONUS * symbionts)
                * _health_factor(health)
            )

        served = min(demand, capacity)

        # Health: heat damages in proportion to symbionts still retained
        # (bleaching protects the core); overload wears it down; cool,
        # unstressed ticks recover, faster with symbionts present.
        if heat > HEAT_THRESHOLD:
            excess = (heat - HEAT_THRESHOLD) / (1.0 - HEAT_THRESHOLD)
            health -= 0.02 * excess * (0.15 + 0.85 * symbionts)
        else:
            health += 0.008 + 0.006 * symbionts
        health -= _overload_damage(demand, capacity)
        health = _clamp(health, 0.0, 1.0)

        cost += layers * (CORAL_LAYER_COST + CORAL_SYMBIONT_COST * symbionts)
        history.append(
            {
                "tick": point["tick"],
                "demand": demand,
                "capacity": capacity,
                "served": served,
                "health": health,
                "symbionts": symbionts,
                "layers": layers,
                "cost": cost,
            }
        )
    return history, bleach_ticks


def _run_monolith(trace):
    block = MONOLITH_START_CAPACITY     # intact capacity right now
    target = MONOLITH_START_CAPACITY    # provisioned capacity
    health = 1.0
    damaged = False
    history = []

    for point in trace:
        demand, heat, storm = point["demand"], point["heat"], point["storm_damage"]

        # Storm/heat damage hits the whole single block.
        if storm > 0:
            block *= 1.0 - MONOLITH_STORM_LOSS * storm
            health = _clamp(health - 0.6 * storm, 0.0, 1.0)
            damaged = True

        # Slow scaling steps on a fixed cadence.
        if point["tick"] % MONOLITH_STEP_EVERY == 0 and point["tick"] > 0:
            if demand > 0.95 * target:
                target += MONOLITH_STEP
            elif demand < 0.55 * target and target > MONOLITH_STEP:
                target -= MONOLITH_STEP / 2.0

        # Build toward target, or repair damage, slowly either way.
        if block < target:
            rate = MONOLITH_REPAIR_RATE if damaged else MONOLITH_BUILD_RATE
            block = min(target, block + rate)
            if block >= target:
                damaged = False
        elif block > target:
            block = max(target, block - MONOLITH_BUILD_RATE)

        capacity = block * _health_factor(health)
        served = min(demand, capacity)

        if heat > HEAT_THRESHOLD:
            excess = (heat - HEAT_THRESHOLD) / (1.0 - HEAT_THRESHOLD)
            health -= 0.012 * excess  # whole block cooks; no shedding
        else:
            health += 0.006          # slow repair of the single block
        health -= _overload_damage(demand, capacity)
        health = _clamp(health, 0.0, 1.0)

        history.append(
            {
                "tick": point["tick"],
                "demand": demand,
                "capacity": capacity,
                "served": served,
                "health": health,
                "symbionts": 0.0,     # baselines have no symbionts
                "layers": 1,          # one big block, always
                "cost": target * MONOLITH_UNIT_COST,
            }
        )
    return history, 0


def _run_microservices(trace):
    units = MICRO_START_UNITS
    failed = 0.0        # fraction of fleet currently failed (cascade state)
    health = 1.0
    history = []

    for point in trace:
        demand, heat, storm = point["demand"], point["heat"], point["storm_damage"]
        cost = 0.0

        # Storm knocks out a fraction of units (partial failure).
        if storm > 0:
            units = max(2.0, units * (1.0 - MICRO_STORM_LOSS * storm))
            health = _clamp(health - 0.3 * storm, 0.0, 1.0)

        # Cascade risk under heat: failures beget failures. The failed
        # fraction grows faster the more of the fleet is already down;
        # cool ticks heal it as units are replaced.
        if heat > HEAT_THRESHOLD:
            excess = (heat - HEAT_THRESHOLD) / (1.0 - HEAT_THRESHOLD)
            failed += excess * (MICRO_CASCADE_BASE + MICRO_CASCADE_FEEDBACK * failed)
            failed = min(MICRO_FAILURE_CAP, failed)
        else:
            failed = max(0.0, failed - MICRO_FAILURE_RECOVERY)

        # Fast elastic scaling toward demand (with headroom), rate-capped.
        effective_unit = MICRO_UNIT_CAPACITY * (1.0 - failed)
        wanted = min(24.0, max(2.0, math.ceil(demand * 1.05 / effective_unit)))
        step = _clamp(wanted - units, -MICRO_MAX_STEP, MICRO_MAX_STEP)
        if step > 0:
            cost += MICRO_UNIT_START_COST * step
        units += step

        capacity = (
            units * MICRO_UNIT_CAPACITY * (1.0 - failed) * _health_factor(health)
        )
        served = min(demand, capacity)

        if heat > HEAT_THRESHOLD:
            excess = (heat - HEAT_THRESHOLD) / (1.0 - HEAT_THRESHOLD)
            health -= 0.006 * excess * (1.0 + failed)  # cascade wears core
        else:
            health += 0.02             # units are replaceable: fast heal
        health -= _overload_damage(demand, capacity)
        health = _clamp(health, 0.0, 1.0)

        # Coordination cost grows with the square of the unit count.
        cost += units * MICRO_UNIT_COST + MICRO_COORDINATION_COST * units ** 2
        history.append(
            {
                "tick": point["tick"],
                "demand": demand,
                "capacity": capacity,
                "served": served,
                "health": health,
                "symbionts": 0.0,     # baselines have no symbionts
                "layers": units,      # structural units = service units
                "cost": cost,
            }
        )
    return history, 0


_RUNNERS = {
    "coral": _run_coral,
    "monolith": _run_monolith,
    "microservices": _run_microservices,
}


def _recovery_ticks(history):
    """Ticks after the worst tick until per-tick availability >= 0.95.

    The worst tick is the one with the lowest served/demand ratio.
    Returns 0 if availability never dropped below 0.95, or None if it
    never climbed back to 0.95 after the worst tick.
    """
    ratios = [
        (h["served"] / h["demand"] if h["demand"] > 0 else 1.0) for h in history
    ]
    worst = min(range(len(ratios)), key=lambda i: ratios[i])
    if ratios[worst] >= 0.95:
        return 0
    for tick in range(worst + 1, len(ratios)):
        if ratios[tick] >= 0.95:
            return tick - worst
    return None


def run_simulation(policy, scenario, seed=42):
    """Run one policy against one scenario; return the result dict.

    ``scenario`` is a name in ``SCENARIOS``. Unknown policy or scenario
    raises ``ValueError``. The demand/stress trace is generated up front
    from scenario+seed and deep-copied per run, so all policies face the
    identical trace.
    """
    if policy not in POLICIES:
        raise ValueError(
            "unknown policy %r (choose from %s)" % (policy, ", ".join(POLICIES))
        )
    trace = generate_trace(scenario, seed)  # raises ValueError if unknown
    history, bleach_ticks = _RUNNERS[policy](copy.deepcopy(trace))

    served = sum(h["served"] for h in history)
    demand = sum(h["demand"] for h in history)
    total_cost = sum(h["cost"] for h in history)
    capacities = [h["capacity"] for h in history]
    healths = [h["health"] for h in history]
    return {
        "policy": policy,
        "scenario": scenario,
        "seed": seed,
        "ticks": len(history),
        "availability": served / demand if demand > 0 else 1.0,
        "served": served,
        "demand": demand,
        "mean_capacity": sum(capacities) / len(capacities),
        "final_capacity": capacities[-1],
        "peak_capacity": max(capacities),
        "total_cost": total_cost,
        "cost_per_served": total_cost / served if served > 0 else 0.0,
        "min_health": min(healths),
        "final_health": healths[-1],
        "bleach_ticks": bleach_ticks,
        "recovery_ticks": _recovery_ticks(history),
        "history": history,
    }
