"""Independent arithmetic and causality checks using only invented histories."""

from dataclasses import replace
from datetime import date, timedelta
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mtf2.screen import Bar, TrendProfile, percentile_ranks, screen_files, screen_universe


ROOT = Path(__file__).resolve().parents[1]


class TechnicalScreenTests(unittest.TestCase):
    def setUp(self):
        self.days = [date(2024, 1, 1) + timedelta(days=i) for i in range(10)]
        self.profile = TrendProfile("small_synthetic_only", 2, 3, 4, 1, 5, .30, .25, 4, 70)
        self.universe = {"schema_version": 1, "as_of": self.days[-1].isoformat(),
                         "available_as_of": self.days[-1].isoformat(), "data_kind": "synthetic",
                         "source": "invented", "price_basis": "raw", "prices_same_basis": True,
                         "members": [{"symbol": s, "security_id": "test:" + s} for s in ("A", "B")]}
        self.histories = {"A": [Bar(d, 10+i, 11+i, 9+i, 10+i, 100) for i, d in enumerate(self.days)],
                          "B": [Bar(d, 20, 21, 19, 20, 100) for d in self.days]}

    def run_screen(self, **kwargs):
        args = dict(sessions=self.days, as_of=self.days[-1], universe=self.universe, profile=self.profile)
        args.update(kwargs)
        return screen_universe(self.histories, **args)

    def result(self, **kwargs):
        return self.run_screen(**kwargs)["results"][0]

    def test_manual_moving_averages_extrema_return_and_eight_rules(self):
        report = self.run_screen()
        result = report["results"][0]
        f = result["features"]
        self.assertEqual(f["sma_short"], 18.5)
        self.assertEqual(f["sma_middle"], 18)
        self.assertEqual(f["sma_long"], 17.5)
        self.assertEqual(f["sma_long_lagged"], 16.5)
        self.assertEqual(f["year_low"], 14)
        self.assertEqual(f["year_high"], 20)
        self.assertAlmostEqual(f["rs_period_return"], 19 / 15 - 1)
        self.assertEqual(f["rs_proxy_percentile"], 75)
        self.assertEqual(len({c["code"] for c in result["criteria"]}), 8)
        self.assertTrue(result["technical_match"])
        self.assertEqual(report["technical_matches"], ["A"])
        self.assertFalse(report["buy_signals_generated"])
        self.assertFalse(report["strategy_evaluation_performed"])
        self.assertFalse(report["relative_strength"]["is_ibd_rating"])

    def test_flat_series_does_not_satisfy_strict_ma_conditions(self):
        result = self.run_screen()["results"][1]
        self.assertEqual(result["decision"], "REJECTED")
        self.assertIn("middle_above_long", result["failed_criteria"])
        self.assertIn("long_average_rising", result["failed_criteria"])

    def test_close_above_all_averages_does_not_replace_average_ordering(self):
        closes = [30, 30, 30, 30, 30, 30, 80, 70, 10, 90]
        self.histories["A"] = [Bar(d, c, c+1, c-1, c, 100) for d, c in zip(self.days, closes)]
        result = self.result()
        checks = {c["code"]: c["passed"] for c in result["criteria"]}
        self.assertTrue(checks["price_above_middle_and_long"])
        self.assertTrue(checks["price_above_short"])
        self.assertFalse(checks["middle_above_long"])
        self.assertFalse(checks["short_above_middle_and_long"])

    def test_intraday_extrema_are_used_instead_of_minimum_maximum_close(self):
        self.histories["A"][-3] = replace(self.histories["A"][-3], high=100)
        result = self.result()
        self.assertEqual(result["features"]["year_high"], 100)
        self.assertIn("distance_below_year_high", result["failed_criteria"])

    def test_rs_percentile_handles_ties_symmetrically_and_is_order_independent(self):
        ranks = percentile_ranks({"B": 0, "A": .25, "C": .25})
        self.assertAlmostEqual(ranks["B"], 100 / 6)
        self.assertAlmostEqual(ranks["A"], 200 / 3)
        self.assertEqual(ranks["A"], ranks["C"])
        self.assertEqual(percentile_ranks({"A": 1, "B": 1}), {"A": 50, "B": 50})
        self.assertEqual(ranks, percentile_ranks({"C": .25, "A": .25, "B": 0}))

    def test_invalid_rank_populations_are_rejected(self):
        for population in ({"A": .2}, {"A": float("nan"), "B": 1}, {"A": True, "B": 1}):
            with self.subTest(population=population), self.assertRaises(ValueError):
                percentile_ranks(population)

    def test_future_prices_and_future_calendar_do_not_change_historical_calculation(self):
        before = self.run_screen()
        future = self.days[-1] + timedelta(days=1)
        self.histories["A"].append(Bar(future, 1e6, 1e6, 1e6, 1e6, 100))
        self.histories["B"].append(Bar(future, .01, .01, .01, .01, 100))
        self.assertEqual(before, self.run_screen(sessions=self.days + [future]))

    def test_missing_reference_member_disables_rs_without_removing_it(self):
        self.histories["B"].pop(-2)
        report = self.run_screen()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(len(report["results"]), 2)
        self.assertEqual(report["relative_strength"]["ranked_members"], 0)
        self.assertEqual(report["relative_strength"]["unavailable_returns"], ["B"])
        self.assertIsNone(report["results"][0]["features"]["rs_proxy_percentile"])
        self.assertIn(self.days[-2].isoformat(), report["results"][1]["missing_required_sessions"])

    def test_insufficient_history_does_not_shorten_any_window(self):
        self.histories["A"] = self.histories["A"][-3:]
        report = self.run_screen()
        result = report["results"][0]
        self.assertEqual(result["features"]["sma_short"], 18.5)
        self.assertIsNone(result["features"]["sma_long"])
        self.assertEqual(result["decision"], "INCOMPLETE")
        self.assertIsNone(result["technical_match"])

    def test_future_or_wrong_date_universe_is_rejected(self):
        for key in ("as_of", "available_as_of"):
            u = dict(self.universe, **{key: "2024-01-11"})
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_screen(universe=u)

    def test_duplicate_or_missing_security_identity_is_rejected(self):
        for members in ([self.universe["members"][0]] * 2,
                        [{"symbol": "A", "security_id": ""}],
                        [{"symbol": "A", "security_id": "one"}, {"symbol": "B", "security_id": "one"}]):
            with self.subTest(members=members), self.assertRaises(ValueError):
                self.run_screen(universe=dict(self.universe, members=members))

    def test_missing_latest_session_is_not_replaced_with_stale_price(self):
        self.histories["A"].pop()
        self.assertIsNone(self.result()["features"]["close"])
        self.assertEqual(self.result()["decision"], "INCOMPLETE")

    def test_duplicate_or_unsorted_bars_are_rejected_instead_of_repaired(self):
        original = self.histories["A"]
        for bad in (original + [original[-1]], list(reversed(original))):
            self.histories["A"] = bad
            with self.assertRaises(ValueError):
                self.run_screen()

    def test_invalid_ohlcv_are_rejected(self):
        original = self.histories["A"][-1]
        for changes in ({"close": float("nan")}, {"volume": -1}, {"low": 30},
                        {"open": 0}, {"close": "19"}, {"close": True}):
            self.histories["A"][-1] = replace(original, **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.run_screen()

    def test_calendar_requires_exact_session_and_order(self):
        for days in (self.days[:-1], self.days + [self.days[-1]], list(reversed(self.days)), self.days[1:]):
            with self.subTest(days=days), self.assertRaises(ValueError):
                self.run_screen(sessions=days)

    def test_invalid_profiles_are_rejected(self):
        for changes in ({"ma_short": 3}, {"ma_rise_lag": 0}, {"year_sessions": True},
                        {"max_below_high": 1}, {"rs_min_percentile": 101}, {"min_above_low": float("nan")}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.profile, **changes)

    def test_thresholds_are_inclusive_and_high_does_not_exclude_new_high(self):
        self.histories["A"][-1] = Bar(self.days[-1], 20, 20, 20, 20, 100)
        result = self.result(profile=replace(self.profile, min_above_low=20/14-1))
        checks = {c["code"]: c["passed"] for c in result["criteria"]}
        self.assertTrue(checks["distance_above_year_low"])
        self.assertTrue(checks["distance_below_year_high"])

    def test_rs_exact_threshold_passes_without_rounding_up_a_failure(self):
        self.assertTrue(self.result(profile=replace(self.profile, rs_min_percentile=75))["technical_match"])
        self.assertFalse(self.result(profile=replace(self.profile, rs_min_percentile=75.0001))["technical_match"])


class FileScreenTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        spec = importlib.util.spec_from_file_location("synthetic_screen_generator", ROOT / "examples/synthetic/generate_screen.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch("builtins.print"):
            module.generate(self.root)
        self.panel = self.root / "panel.csv"
        self.calendar = self.root / "sessions.csv"
        self.universe = self.root / "universe.json"
        self.profile = ROOT / "configs/minervini_2013_research_draft.json"
        self.as_of = date.fromisoformat(json.loads(self.universe.read_text())["as_of"])

    def screen(self):
        return screen_files(self.panel, calendar_path=self.calendar, universe_path=self.universe,
                            profile_path=self.profile, as_of=self.as_of)

    def command(self, output):
        return [sys.executable, "-m", "mtf2", "screen-universe", str(self.panel),
                "--calendar", str(self.calendar), "--universe", str(self.universe),
                "--profile", str(self.profile), "--as-of", str(self.as_of), "--output", str(output)]

    def test_full_size_profile_runs_offline_and_fingerprints_inputs(self):
        with patch.object(socket, "socket", side_effect=AssertionError("No network")):
            report = self.screen()
        self.assertEqual(report["technical_matches"], ["LEADER"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(set(report["inputs"]), {"prices", "calendar", "universe", "profile"})
        self.assertTrue(all(len(item["sha256"]) == 64 for item in report["inputs"].values()))
        json.dumps(report, allow_nan=False)

    def test_reused_symbol_identity_is_not_grafted(self):
        self.panel.write_text(self.panel.read_text().replace("synthetic:LEADER", "other_entity", 1))
        with self.assertRaisesRegex(ValueError, "Mixed security identity"):
            self.screen()

    def test_csv_width_and_numeric_failures_are_rejected(self):
        original = self.panel.read_text()
        rows = original.splitlines()
        for content in (rows[0] + "\n" + rows[1] + ",extra\n", original.replace(",20.0,", ",NaN,", 1)):
            self.panel.write_text(content)
            with self.assertRaises(ValueError):
                self.screen()

    def test_cli_emits_explanations_and_refuses_overwriting_all_inputs(self):
        output = self.root / "screen.json"
        result = subprocess.run(self.command(output), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text())["technical_matches"], ["LEADER"])
        for source in (self.panel, self.calendar, self.universe, self.profile):
            original = source.read_bytes()
            result = subprocess.run(self.command(source), cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(source.read_bytes(), original)

    def test_cli_rejects_hardlink_overwrite(self):
        alias = self.root / "alias.csv"
        alias.hardlink_to(self.panel)
        original = self.panel.read_bytes()
        result = subprocess.run(self.command(alias), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.panel.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
