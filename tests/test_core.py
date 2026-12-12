"""Slice A tests: core reef simulation (see CONTRACT.md).

Simulation only; these tests pin the mechanism and its honest
trade-offs (coral must keep losing somewhere), not real-world claims.
"""

import unittest

from coral import POLICIES, SCENARIOS, generate_trace, run_simulation
from coral.core import CORAL_ACCRETION_RATE

RESULT_KEYS = {
    "policy", "scenario", "seed", "ticks", "availability", "served",
    "demand", "mean_capacity", "final_capacity", "peak_capacity",
    "total_cost", "cost_per_served", "min_health", "final_health",
    "bleach_ticks", "recovery_ticks", "history",
}
HISTORY_KEYS = {
    "tick", "demand", "capacity", "served", "health", "symbionts",
    "layers", "cost",
}


class ContractShapeTest(unittest.TestCase):
    def test_policies_and_scenarios(self):
        self.assertEqual(POLICIES, ("coral", "monolith", "microservices"))
        for name in ("calm_growth", "heatwave", "storm",
                     "heat_and_storm", "volatile"):
            self.assertIn(name, SCENARIOS)
            spec = SCENARIOS[name]
            for key in ("ticks", "base_demand", "demand_growth",
                        "heat_windows", "heat_level",
                        "storm_tick", "storm_damage"):
                self.assertIn(key, spec)

    def test_result_and_history_keys_and_length(self):
        for policy in POLICIES:
            for scenario in SCENARIOS:
                result = run_simulation(policy, scenario, seed=42)
                self.assertEqual(set(result), RESULT_KEYS)
                self.assertEqual(result["policy"], policy)
                self.assertEqual(result["scenario"], scenario)
                self.assertEqual(result["seed"], 42)
                self.assertEqual(result["ticks"], SCENARIOS[scenario]["ticks"])
                self.assertEqual(len(result["history"]), result["ticks"])
                for entry in result["history"]:
                    self.assertEqual(set(entry), HISTORY_KEYS)

    def test_bounds(self):
        for policy in POLICIES:
            for scenario in SCENARIOS:
                result = run_simulation(policy, scenario, seed=7)
                self.assertGreaterEqual(result["availability"], 0.0)
                self.assertLessEqual(result["availability"], 1.0)
                self.assertAlmostEqual(
                    result["availability"],
                    result["served"] / result["demand"],
                )
                self.assertGreater(result["cost_per_served"], 0.0)
                for entry in result["history"]:
                    self.assertGreaterEqual(entry["health"], 0.0)
                    self.assertLessEqual(entry["health"], 1.0)
                    self.assertGreaterEqual(entry["symbionts"], 0.0)
                    self.assertLessEqual(entry["symbionts"], 1.0)
                    self.assertGreaterEqual(entry["capacity"], 0.0)
                    self.assertGreaterEqual(entry["cost"], 0.0)
                    self.assertLessEqual(entry["served"], entry["demand"])
                    self.assertLessEqual(entry["served"], entry["capacity"] + 1e-9)

    def test_unknown_names_raise(self):
        with self.assertRaises(ValueError):
            run_simulation("kelp", "storm")
        with self.assertRaises(ValueError):
            run_simulation("coral", "tsunami")
        with self.assertRaises(ValueError):
            generate_trace("tsunami")


class DeterminismAndFairnessTest(unittest.TestCase):
    def test_deterministic_same_seed(self):
        first = run_simulation("coral", "heat_and_storm", seed=42)
        second = run_simulation("coral", "heat_and_storm", seed=42)
        self.assertEqual(first, second)

    def test_different_seed_different_trace(self):
        self.assertNotEqual(
            generate_trace("volatile", seed=1),
            generate_trace("volatile", seed=2),
        )

    def test_identical_trace_across_policies(self):
        for scenario in SCENARIOS:
            demands = {
                policy: [h["demand"] for h in
                         run_simulation(policy, scenario, seed=42)["history"]]
                for policy in POLICIES
            }
            self.assertEqual(demands["coral"], demands["monolith"])
            self.assertEqual(demands["coral"], demands["microservices"])
            trace = generate_trace(scenario, seed=42)
            self.assertEqual(
                demands["coral"], [point["demand"] for point in trace]
            )


class CoralMechanicsTest(unittest.TestCase):
    def test_accretion_is_rate_limited(self):
        history = run_simulation("coral", "calm_growth")["history"]
        deltas = [b["layers"] - a["layers"]
                  for a, b in zip(history, history[1:])]
        self.assertLessEqual(max(deltas), CORAL_ACCRETION_RATE + 1e-9)
        self.assertGreater(history[-1]["layers"], history[0]["layers"])

    def test_bleaching_sheds_and_protects(self):
        coral = run_simulation("coral", "heatwave")
        monolith = run_simulation("monolith", "heatwave")
        history = coral["history"]
        # Symbionts are shed during the heat window (ticks 40-85)...
        self.assertGreater(coral["bleach_ticks"], 0)
        self.assertLess(min(h["symbionts"] for h in history[45:80]), 0.2)
        # ...capacity pays for it (multiplier gone mid-heatwave)...
        self.assertLess(history[60]["capacity"], history[35]["capacity"])
        # ...but the core is protected: coral health holds up far
        # better than the monolith block that cannot shed anything.
        self.assertGreater(coral["min_health"], monolith["min_health"])
        self.assertGreater(coral["final_health"], monolith["final_health"])
        # Symbionts return slowly once cool: back near full by the end,
        # but not immediately after the heat window closes at tick 85.
        self.assertLess(history[90]["symbionts"], 0.5)
        self.assertGreater(history[-1]["symbionts"], 0.9)

    def test_no_bleaching_when_calm(self):
        coral = run_simulation("coral", "calm_growth")
        self.assertEqual(coral["bleach_ticks"], 0)
        self.assertTrue(all(h["symbionts"] == 1.0 for h in coral["history"]))

    def test_storm_breakage_and_regrowth(self):
        coral = run_simulation("coral", "storm")
        monolith = run_simulation("monolith", "storm")
        history = coral["history"]
        storm_tick = SCENARIOS["storm"]["storm_tick"]
        # Layers break at the storm tick...
        self.assertLess(history[storm_tick]["layers"],
                        0.75 * history[storm_tick - 1]["layers"])
        self.assertLess(history[storm_tick]["capacity"],
                        history[storm_tick - 1]["capacity"])
        # ...then regrow from the surviving skeleton.
        self.assertGreater(history[storm_tick + 20]["layers"],
                           history[storm_tick]["layers"])
        self.assertIsNotNone(coral["recovery_ticks"])
        # Coral recovers from a storm far faster than the monolith's
        # single damaged block.
        self.assertLess(coral["recovery_ticks"], monolith["recovery_ticks"])

    def test_regrowth_faster_than_cold_start(self):
        history = run_simulation("coral", "storm")["history"]
        storm_tick = SCENARIOS["storm"]["storm_tick"]
        regrowth_rate = (
            history[storm_tick + 10]["layers"] - history[storm_tick]["layers"]
        ) / 10.0
        self.assertGreater(regrowth_rate, CORAL_ACCRETION_RATE)


class BaselineMechanicsTest(unittest.TestCase):
    def test_baselines_have_no_symbionts_or_bleaching(self):
        for policy in ("monolith", "microservices"):
            for scenario in SCENARIOS:
                result = run_simulation(policy, scenario)
                self.assertEqual(result["bleach_ticks"], 0)
                self.assertTrue(
                    all(h["symbionts"] == 0.0 for h in result["history"])
                )

    def test_monolith_is_one_block(self):
        history = run_simulation("monolith", "volatile")["history"]
        self.assertTrue(all(h["layers"] == 1 for h in history))

    def test_microservices_elastic_but_coordination_costly(self):
        micro = run_simulation("microservices", "calm_growth")
        monolith = run_simulation("monolith", "calm_growth")
        # Elastic scaling tracks calm growth...
        self.assertGreaterEqual(micro["availability"], monolith["availability"])
        self.assertGreater(micro["history"][-1]["layers"],
                           micro["history"][0]["layers"])
        # ...at a coordination premium over the cheap monolith.
        self.assertGreater(micro["cost_per_served"],
                           monolith["cost_per_served"])

    def test_microservices_heat_cascade_costs(self):
        # Autoscaling against cascade failures keeps availability up
        # in a heatwave but makes it the most expensive policy there.
        micro = run_simulation("microservices", "heatwave")
        coral = run_simulation("coral", "heatwave")
        monolith = run_simulation("monolith", "heatwave")
        self.assertGreater(micro["cost_per_served"], coral["cost_per_served"])
        self.assertGreater(micro["cost_per_served"],
                           monolith["cost_per_served"])


class HonestLossesTest(unittest.TestCase):
    """Coral must not win everything: pin its known losses."""

    def test_coral_loses_calm_growth(self):
        coral = run_simulation("coral", "calm_growth")
        monolith = run_simulation("monolith", "calm_growth")
        micro = run_simulation("microservices", "calm_growth")
        # Slow accretion cannot track fast calm growth.
        self.assertLess(coral["availability"], monolith["availability"])
        self.assertLess(coral["availability"], micro["availability"])
        # And the monolith is the cheapest capacity when nothing breaks.
        self.assertLess(monolith["cost_per_served"], coral["cost_per_served"])

    def test_coral_loses_heatwave_availability(self):
        # Bleaching protects health by sacrificing capacity: coral
        # serves less of the demand than the monolith during heat.
        coral = run_simulation("coral", "heatwave")
        monolith = run_simulation("monolith", "heatwave")
        self.assertLess(coral["availability"], monolith["availability"])

    def test_coral_wins_storm_vs_monolith(self):
        # The flip side: distributed structure + regrowth beats the
        # brittle single block when a storm hits.
        coral = run_simulation("coral", "storm")
        monolith = run_simulation("monolith", "storm")
        self.assertGreater(coral["availability"], monolith["availability"])
        self.assertGreater(coral["min_health"], monolith["min_health"])


if __name__ == "__main__":
    unittest.main()
