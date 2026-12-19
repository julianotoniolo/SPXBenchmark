"""Arithmetic, negative controls and timing checks for proposed VCP rules."""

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

from mtf2.screen import Bar
from mtf2.vcp import VcpProfile, analyze_vcp, scan_setup_files


ROOT = Path(__file__).resolve().parents[1]


class VcpTests(unittest.TestCase):
    def setUp(self):
        self.days = [date(2024, 1, 1) + timedelta(days=i) for i in range(41)]
        self.profile = VcpProfile("invented_only", 40, 2, 2, 6, .8, .08, 15, 3, 10, .7, 1.35, .05)
        anchors = {0: 99, 2: 100, 9: 80, 16: 98, 23: 88, 29: 97, 34: 92, 39: 96, 40: 98}
        prices = []
        for i in range(41):
            if i in anchors:
                prices.append(anchors[i])
            else:
                left = max(k for k in anchors if k < i)
                right = min(k for k in anchors if k > i)
                prices.append(anchors[left] + (anchors[right] - anchors[left]) * (i-left) / (right-left))
        self.bars = [Bar(d, c, c, c, c, 400 if 37 <= i <= 39 else (1800 if i == 40 else 1000))
                     for i, (d, c) in enumerate(zip(self.days, prices))]

    def analyze(self, **kwargs):
        params = dict(sessions=self.days, as_of=self.days[-1], profile=self.profile)
        params.update(kwargs)
        return analyze_vcp(self.bars, **params)

    def criterion(self, report, part, code):
        return next(c["passed"] for c in report[part]["criteria"] if c["code"] == code)

    def test_manual_three_contractions_pivot_volume_and_invalidation(self):
        report = self.analyze()
        setup = report["setup"]
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(setup["selected_contractions"]), 3)
        for expected, actual in zip((20/100, 10/98, 5/97), setup["selected_contractions"]):
            self.assertAlmostEqual(actual["depth"], expected)
        self.assertEqual(setup["pivot"], 97)
        self.assertEqual(setup["final_low"], 92)
        self.assertEqual(setup["final_low_age_sessions"], 5)
        self.assertEqual(setup["dryup_average_volume"], 400)
        self.assertEqual(setup["dryup_baseline_volume"], 1000)
        self.assertEqual(setup["dryup_ratio"], .4)
        self.assertEqual(report["trigger"]["prior_average_volume"], 820)
        self.assertAlmostEqual(report["trigger"]["volume_ratio"], 1800/820)
        self.assertTrue(report["entry_pattern_match"])
        self.assertFalse(report["buy_signals_generated"])
        self.assertFalse(report["strategy_evaluation_performed"])

    def test_all_pivots_are_confirmed_before_breakout_day(self):
        report = self.analyze()
        self.assertEqual(report["setup_as_of"], self.days[-2].isoformat())
        for point in report["setup"]["confirmed_pivots"]:
            self.assertLessEqual(point["confirmed_at"], report["setup_as_of"])
            self.assertLess(point["session"], point["confirmed_at"])

    def test_future_prices_and_sessions_never_change_the_historical_result(self):
        before = self.analyze()
        future = self.days[-1] + timedelta(days=1)
        self.bars.append(Bar(future, 1000, 2000, 1, 1500, 1e8))
        self.assertEqual(before, self.analyze(sessions=self.days + [future]))

    def test_breakout_bar_cannot_rewrite_setup_or_volume_baseline(self):
        before = self.analyze()
        self.bars[-1] = Bar(self.days[-1], 105, 110, 100, 108, 1e6)
        after = self.analyze()
        self.assertEqual(before["setup"], after["setup"])
        self.assertEqual(before["trigger"]["prior_average_volume"], after["trigger"]["prior_average_volume"])

    def test_unconfirmed_trough_is_unavailable_until_its_confirmation_date(self):
        profile = replace(self.profile, lookback_sessions=30)
        early = self.analyze(as_of=self.days[36], profile=profile)
        later = self.analyze(as_of=self.days[37], profile=profile)
        self.assertNotIn(self.days[34].isoformat(), [p["low_session"] for p in early["setup"]["all_contractions"]])
        self.assertIn(self.days[34].isoformat(), [p["low_session"] for p in later["setup"]["all_contractions"]])

    def test_flat_base_is_not_automatically_labeled_vcp(self):
        self.bars = [Bar(d, 100, 101, 99, 100, 1000) for d in self.days]
        report = self.analyze()
        self.assertFalse(report["entry_pattern_match"])
        self.assertFalse(report["setup"]["price_geometry_match"])
        self.assertEqual(report["status"], "PASS")

    def test_monotone_price_with_no_swings_is_not_a_vcp(self):
        self.bars = [Bar(d, 50+i, 50+i, 50+i, 50+i, 1000) for i, d in enumerate(self.days)]
        self.assertFalse(self.analyze()["entry_pattern_match"])

    def test_widening_final_contraction_is_rejected(self):
        bar = self.bars[34]
        self.bars[34] = Bar(bar.session, 85, 85, 85, 85, bar.volume)
        report = self.analyze()
        self.assertFalse(self.criterion(report, "setup", "progressively_shallower"))
        self.assertFalse(self.criterion(report, "setup", "final_contraction_tight"))
        self.assertFalse(report["entry_pattern_match"])

    def test_missing_dryup_prevents_candidate_despite_price_breakout(self):
        for i in range(37, 40):
            self.bars[i] = replace(self.bars[i], volume=1000)
        report = self.analyze()
        self.assertTrue(report["setup"]["price_geometry_match"])
        self.assertFalse(self.criterion(report, "setup", "volume_dryup"))
        self.assertFalse(report["entry_pattern_match"])

    def test_missing_breakout_volume_prevents_candidate(self):
        self.bars[-1] = replace(self.bars[-1], volume=1000)
        report = self.analyze()
        self.assertTrue(report["setup"]["matched"])
        self.assertFalse(self.criterion(report, "trigger", "volume_expansion"))
        self.assertFalse(report["entry_pattern_match"])

    def test_intraday_cross_without_closing_cross_is_rejected(self):
        self.bars[-1] = Bar(self.days[-1], 96, 99, 95, 96, 1800)
        report = self.analyze()
        self.assertFalse(self.criterion(report, "trigger", "close_crosses_frozen_pivot"))
        self.assertFalse(report["entry_pattern_match"])

    def test_overextended_close_is_rejected(self):
        self.bars[-1] = Bar(self.days[-1], 110, 110, 110, 110, 1800)
        report = self.analyze()
        self.assertTrue(self.criterion(report, "trigger", "close_crosses_frozen_pivot"))
        self.assertFalse(self.criterion(report, "trigger", "extension_within_limit"))
        self.assertFalse(report["entry_pattern_match"])

    def test_previous_intraday_breakout_cannot_be_reused_as_fresh_setup(self):
        self.bars[-2] = replace(self.bars[-2], high=98)
        report = self.analyze()
        self.assertFalse(self.criterion(report, "setup", "pivot_not_previously_crossed"))
        self.assertFalse(report["entry_pattern_match"])

    def test_unconfirmed_undercut_invalidates_old_final_low(self):
        self.bars[-2] = replace(self.bars[-2], low=91)
        report = self.analyze()
        self.assertFalse(self.criterion(report, "setup", "final_low_not_undercut"))
        self.assertFalse(report["entry_pattern_match"])

    def test_breakout_day_undercut_does_not_invent_intraday_execution_order(self):
        self.bars[-1] = replace(self.bars[-1], low=91)
        report = self.analyze()
        self.assertFalse(self.criterion(report, "trigger", "bar_above_final_low"))
        self.assertFalse(report["entry_pattern_match"])

    def test_zero_volume_is_unknown_not_evidence_of_no_supply(self):
        for index in (28, 38, 40):
            with self.subTest(index=index):
                original = self.bars[index]
                self.bars[index] = replace(original, volume=0)
                report = self.analyze()
                self.assertEqual(report["status"], "INCOMPLETE")
                self.assertIsNot(report["entry_pattern_match"], True)
                self.bars[index] = original

    def test_missing_bar_or_current_session_is_not_filled(self):
        for index in (21, 40):
            with self.subTest(index=index):
                bars = self.bars[:index] + self.bars[index+1:]
                report = analyze_vcp(bars, sessions=self.days, as_of=self.days[-1], profile=self.profile)
                self.assertEqual(report["status"], "INCOMPLETE")
                self.assertIn(self.days[index].isoformat(), report["missing_required_sessions"])
                self.assertIsNone(report["entry_pattern_match"])

    def test_ambiguous_outside_bar_never_creates_a_validated_pair(self):
        self.bars[20] = replace(self.bars[20], high=105, low=70)
        report = self.analyze()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertIn(self.days[20].isoformat(), report["setup"]["ambiguous_pivot_sessions"])
        self.assertIsNot(report["entry_pattern_match"], True)

    def test_stale_final_contraction_is_rejected(self):
        report = self.analyze(profile=replace(self.profile, max_low_age=2))
        self.assertFalse(self.criterion(report, "setup", "final_low_recent"))

    def test_dryup_window_must_belong_to_the_final_contraction(self):
        report = self.analyze(profile=replace(self.profile, dryup_sessions=20))
        self.assertFalse(self.criterion(report, "setup", "dryup_inside_final_contraction"))

    def test_invalid_profiles_and_calendars_are_rejected(self):
        for changes in ({"pivot_radius": 0}, {"lookback_sessions": 4}, {"min_contractions": 1},
                        {"max_contractions": 7}, {"max_depth_ratio": 1}, {"max_dryup_ratio": True},
                        {"max_final_depth": float("nan")}, {"breakout_volume_ratio": 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.profile, **changes)
        for days in (self.days[:-1], self.days + [self.days[-1]], list(reversed(self.days))):
            with self.assertRaises(ValueError):
                self.analyze(sessions=days)


class SetupPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        spec = importlib.util.spec_from_file_location("invented_vcp_generator", ROOT / "examples/synthetic/generate_vcp.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch("builtins.print"):
            module.generate(self.root)
        self.panel = self.root / "panel.csv"
        self.calendar = self.root / "sessions.csv"
        self.universe = self.root / "universe.json"
        self.trend_profile = ROOT / "configs/minervini_2013_research_draft.json"
        self.vcp_profile = self.root / "vcp_profile.json"
        self.vcp_profile.write_bytes((ROOT / "configs/vcp_geometry_research_draft.json").read_bytes())
        self.as_of = date.fromisoformat(json.loads(self.universe.read_text())["as_of"])

    def scan(self):
        return scan_setup_files(self.panel, calendar_path=self.calendar, universe_path=self.universe,
                                profile_path=self.trend_profile, vcp_profile_path=self.vcp_profile, as_of=self.as_of)

    def command(self, output):
        return [sys.executable, "-m", "mtf2", "scan-setups", str(self.panel),
                "--as-of", str(self.as_of), "--calendar", str(self.calendar),
                "--universe", str(self.universe), "--profile", str(self.trend_profile),
                "--vcp-profile", str(self.vcp_profile), "--output", str(output)]

    def test_pipeline_combines_trend_and_pattern_without_orders_or_network(self):
        with patch.object(socket, "socket", side_effect=AssertionError("No network")):
            report = self.scan()
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["entry_candidates"], ["LEADER"])
        self.assertEqual(len(report["results"]), 3)
        self.assertEqual(len(report["inputs"]), 5)
        self.assertFalse(report["execution_assumed"])
        self.assertFalse(report["buy_signals_generated"])
        self.assertFalse(report["strategy_evaluation_performed"])
        json.dumps(report, allow_nan=False)

    def test_geometric_pattern_cannot_bypass_trend_filter(self):
        config = json.loads(self.trend_profile.read_text())
        config["parameters"]["rs_min_percentile"] = 100
        self.trend_profile = self.root / "stricter_synthetic_profile.json"
        self.trend_profile.write_text(json.dumps(config))
        report = self.scan()
        leader = next(r for r in report["results"] if r["symbol"] == "LEADER")
        self.assertTrue(leader["vcp"]["entry_pattern_match"])
        self.assertFalse(leader["technical_match"])
        self.assertFalse(leader["entry_candidate"])
        self.assertEqual(report["entry_candidates"], [])

    def test_cli_outputs_pipeline_and_refuses_overwriting_every_input(self):
        output = self.root / "setups.json"
        result = subprocess.run(self.command(output), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text())["entry_candidates"], ["LEADER"])
        for source in (self.panel, self.calendar, self.universe, self.trend_profile, self.vcp_profile):
            original = source.read_bytes()
            result = subprocess.run(self.command(source), cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(source.read_bytes(), original)

    def test_cli_refuses_hardlink_overwrite(self):
        output = self.root / "alias.json"
        output.hardlink_to(self.vcp_profile)
        original = self.vcp_profile.read_bytes()
        result = subprocess.run(self.command(output), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.vcp_profile.read_bytes(), original)

    def test_profile_must_explicitly_remain_a_draft(self):
        config = json.loads(self.vcp_profile.read_text())
        config["methodology_status"] = "approved"
        self.vcp_profile = self.root / "unsupported_profile.json"
        self.vcp_profile.write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError, "draft"):
            self.scan()


if __name__ == "__main__":
    unittest.main()
