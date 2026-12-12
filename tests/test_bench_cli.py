"""Slice B tests: SPEC, bench, CLI.

Must pass with and without the core simulation present: success paths use
an injected fake core, refusal paths use an injected absent core, and the
subprocess checks adapt to whether the real core is in this checkout.
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

POLICIES = ("coral", "monolith", "microservices")
SCENARIOS = ("calm_growth", "heatwave", "storm", "heat_and_storm", "volatile")


def _load_module(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


bench = _load_module("coral_bench_under_test", ROOT / "bench" / "bench.py")
cli = _load_module("coral_cli_under_test", ROOT / "bin" / "coral")


def _core_present():
    try:
        return importlib.util.find_spec("coral.sim") is not None
    except (ImportError, ValueError):
        return False


def _fake_run_factory(calls):
    def fake_run(policy, scenario, seed=42):
        calls.append((policy, scenario, seed))
        return {
            "policy": policy,
            "scenario": scenario,
            "seed": seed,
            "ticks": 100,
            "availability": 0.9,
            "served": 900.0,
            "demand": 1000.0,
            "mean_capacity": 10.0,
            "final_capacity": 12.0,
            "peak_capacity": 15.0,
            "total_cost": 180.0,
            "cost_per_served": 0.2,
            "min_health": 0.8,
            "final_health": 0.95,
            "bleach_ticks": 5 if policy == "coral" else 0,
            # One seed never recovers: must be counted, not averaged as 0.
            "recovery_ticks": None if seed == 55 else 10,
            "history": [],
        }

    return fake_run


def _fake_loader(calls):
    return lambda: (_fake_run_factory(calls), POLICIES, SCENARIOS)


def _run_quiet(func, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = func(*args, **kwargs)
    return code, out.getvalue(), err.getvalue()


class SpecTest(unittest.TestCase):
    def test_spec_covers_contract_and_disclaims_ietf(self):
        text = (ROOT / "SPEC.md").read_text()
        lowered = text.lower()
        self.assertIn("not an ietf", lowered)
        for topic in (
            "accretion",
            "symbiont",
            "bleaching",
            "storm",
            "regrowth",
            "cost model",
            "symbiont poisoning",
            "fake heat",
            "accretion spam",
            "measurement",
            "honest limits",
            "simulation",
        ):
            self.assertIn(topic, lowered, topic)


class BenchTest(unittest.TestCase):
    def test_refusal_without_core_writes_nothing(self):
        def absent():
            raise bench.CoreAbsentError("core simulation absent (test)")

        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "results.json"
            code, _out, err = _run_quiet(
                bench.main, ["--output", str(output)], _loader=absent
            )
            self.assertEqual(code, 2)
            self.assertIn("refusal", err)
            self.assertFalse(output.exists())

    def test_refusal_leaves_existing_results_untouched(self):
        def absent():
            raise bench.CoreAbsentError("core simulation absent (test)")

        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "results.json"
            output.write_text('{"previous": true}\n')
            code, _out, _err = _run_quiet(
                bench.main, ["--output", str(output)], _loader=absent
            )
            self.assertEqual(code, 2)
            self.assertEqual(output.read_text(), '{"previous": true}\n')

    def test_success_runs_all_combinations_and_writes_means(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "results.json"
            code, out, _err = _run_quiet(
                bench.main,
                ["--output", str(output)],
                _loader=_fake_loader(calls),
            )
            self.assertEqual(code, 0, out)
            self.assertEqual(
                len(calls), len(POLICIES) * len(SCENARIOS) * 5
            )
            payload = json.loads(output.read_text())
        self.assertTrue(payload["simulation"])
        self.assertGreaterEqual(len(payload["seeds"]), 5)
        self.assertEqual(payload["policies"], list(POLICIES))
        self.assertEqual(payload["scenarios"], list(SCENARIOS))
        cell = payload["means"]["heatwave"]["coral"]
        self.assertEqual(cell["runs"], 5)
        self.assertAlmostEqual(cell["availability"], 0.9)
        self.assertAlmostEqual(cell["bleach_ticks"], 5.0)
        # recovery averaged over recovered runs only; the None is counted.
        self.assertAlmostEqual(cell["recovery_ticks"], 10.0)
        self.assertEqual(cell["recovered_runs"], 4)
        self.assertEqual(cell["unrecovered_runs"], 1)

    def test_fewer_than_five_seeds_is_usage_error_and_writes_nothing(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "results.json"
            code, _out, err = _run_quiet(
                bench.main,
                ["--output", str(output), "--seeds", "1,2,3"],
                _loader=_fake_loader(calls),
            )
            self.assertEqual(code, 2)
            self.assertIn("at least 5 seeds", err)
            self.assertFalse(output.exists())
        self.assertEqual(calls, [])

    def test_run_benchmark_rejects_fewer_than_five_seeds(self):
        with self.assertRaises(ValueError):
            bench.run_benchmark(
                _fake_run_factory([]), POLICIES, SCENARIOS, [1, 2]
            )


class CliTest(unittest.TestCase):
    def test_usage_errors_exit_2_and_help_exits_0(self):
        for argv in ([], ["bogus"], ["sim", "--seed", "notanint"]):
            code, _out, _err = _run_quiet(cli.main, argv)
            self.assertEqual(code, 2, argv)
        code, out, _err = _run_quiet(cli.main, ["--help"])
        self.assertEqual(code, 0)
        self.assertIn("demo", out)

    def test_refusal_without_core_for_sim_demo_and_bench(self):
        def absent():
            raise cli.CoreAbsentError("core simulation absent (test)")

        for argv in (["sim"], ["demo"]):
            code, _out, err = _run_quiet(cli.main, argv, _loader=absent)
            self.assertEqual(code, 2, argv)
            self.assertIn("refusal", err)
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "results.json"
            code, _out, err = _run_quiet(
                cli.main,
                ["bench", "--output", str(output)],
                _loader=absent,
            )
            self.assertEqual(code, 2)
            self.assertIn("refusal", err)
            self.assertFalse(output.exists())

    def test_sim_success_and_unknown_names(self):
        calls = []
        code, out, _err = _run_quiet(
            cli.main,
            ["sim", "--policy", "coral", "--scenario", "heatwave", "--seed", "7"],
            _loader=_fake_loader(calls),
        )
        self.assertEqual(code, 0)
        self.assertIn("simulation", out.lower())
        self.assertIn("availability=0.900", out)
        self.assertEqual(calls, [("coral", "heatwave", 7)])

        for argv in (
            ["sim", "--policy", "nope"],
            ["sim", "--scenario", "nope"],
        ):
            code, _out, err = _run_quiet(
                cli.main, argv, _loader=_fake_loader([])
            )
            self.assertEqual(code, 2, argv)
            self.assertIn("unknown", err)

    def test_demo_success_compares_all_policies(self):
        calls = []
        code, out, _err = _run_quiet(
            cli.main, ["demo"], _loader=_fake_loader(calls)
        )
        self.assertEqual(code, 0)
        self.assertEqual([c[0] for c in calls], list(POLICIES))
        self.assertTrue(all(c[1] == "heatwave" for c in calls))
        for policy in POLICIES:
            self.assertIn(policy, out)

    def test_bench_success_via_cli_writes_results(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            output = pathlib.Path(tmp) / "results.json"
            code, _out, _err = _run_quiet(
                cli.main,
                ["bench", "--output", str(output)],
                _loader=_fake_loader(calls),
            )
            self.assertEqual(code, 0)
            self.assertTrue(output.exists())
            self.assertEqual(len(calls), len(POLICIES) * len(SCENARIOS) * 5)


class ExecutableAndSubprocessTest(unittest.TestCase):
    def test_bin_coral_is_executable(self):
        path = ROOT / "bin" / "coral"
        self.assertTrue(path.exists())
        self.assertTrue(os.access(path, os.X_OK), "bin/coral must be executable")
        self.assertTrue(path.read_text().startswith("#!"))

    def test_subprocess_help_and_sim_adapt_to_core_presence(self):
        coral = str(ROOT / "bin" / "coral")
        help_run = subprocess.run(
            [coral, "--help"], capture_output=True, text=True, timeout=60
        )
        self.assertEqual(help_run.returncode, 0, help_run.stderr)

        sim_run = subprocess.run(
            [coral, "sim", "--policy", "coral", "--scenario", "calm_growth"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if _core_present():
            self.assertEqual(sim_run.returncode, 0, sim_run.stderr)
            self.assertIn("availability=", sim_run.stdout)
        else:
            # Refusal path: exit 2, clear message, nothing fabricated.
            self.assertEqual(sim_run.returncode, 2, sim_run.stdout)
            self.assertIn("refusal", sim_run.stderr)
            self.assertIn("core simulation absent", sim_run.stderr)

    def test_subprocess_bench_refuses_without_core_and_writes_nothing(self):
        if _core_present():
            self.skipTest("core present: real bench covered via injected fake")
        results = ROOT / "bench" / "results.json"
        before = results.read_bytes() if results.exists() else None
        run = subprocess.run(
            [sys.executable, str(ROOT / "bench" / "bench.py")],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("refusal", run.stderr)
        after = results.read_bytes() if results.exists() else None
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
