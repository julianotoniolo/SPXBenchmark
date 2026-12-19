"""An invented end-to-end screen and risk plan; never a market replay."""

from decimal import Decimal as D
import csv
import importlib.util
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mtf2.plans import plan_entry_files
from mtf2.risk import json_default
from mtf2.vcp import scan_setup_files


ROOT = Path(__file__).resolve().parents[1]


class RiskPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        spec = importlib.util.spec_from_file_location("invented_risk", ROOT / "examples/synthetic/generate_risk.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch("builtins.print"):
            module.generate(self.root)
        self.calendar = self.root / "sessions.csv"
        self.universe = self.root / "universe.json"
        self.portfolio = self.root / "portfolio.json"
        self.openings = self.root / "openings.csv"
        self.setups = self.root / "setups.json"
        self.profile = self.root / "risk_profile.json"
        self.profile.write_bytes((ROOT / "configs/risk_execution_research_draft.json").read_bytes())
        self.freeze_screen()

    def freeze_screen(self):
        from datetime import date
        as_of = date.fromisoformat(json.loads(self.universe.read_text())["as_of"])
        screen = scan_setup_files(self.root / "panel.csv", calendar_path=self.calendar,
            universe_path=self.universe, profile_path=ROOT / "configs/minervini_2013_research_draft.json",
            vcp_profile_path=ROOT / "configs/vcp_geometry_research_draft.json", as_of=as_of)
        self.setups.write_text(json.dumps(screen))

    def plan(self):
        return plan_entry_files(self.setups, portfolio_path=self.portfolio, openings_path=self.openings,
                                calendar_path=self.calendar, risk_profile_path=self.profile)

    def command(self, output):
        return [sys.executable, "-m", "mtf2", "plan-entries", str(self.setups),
                "--portfolio", str(self.portfolio), "--openings", str(self.openings),
                "--calendar", str(self.calendar), "--risk-profile", str(self.profile), "--output", str(output)]

    def add_second_candidate(self):
        universe = json.loads(self.universe.read_text())
        universe["members"].append({"symbol": "SECOND", "security_id": "synthetic:SECOND"})
        self.universe.write_text(json.dumps(universe))
        panel = self.root / "panel.csv"
        rows = list(csv.DictReader(io.StringIO(panel.read_text())))
        clones = [dict(row, symbol="SECOND", security_id="synthetic:SECOND") for row in rows if row["symbol"] == "LEADER"]
        with panel.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows + clones)
        snapshot = json.loads(self.portfolio.read_text())
        snapshot["candidate_priority"].append({"security_id": "synthetic:SECOND", "issuer_id": "synthetic:issuer:SECOND"})
        self.portfolio.write_text(json.dumps(snapshot))
        self.openings.write_text(self.openings.read_text() + "2024-02-26,SECOND,synthetic:SECOND,USD,98.5\n")
        config = json.loads(self.profile.read_text())
        config["parameters"]["max_open_risk_fraction"] = ".006"
        self.profile.write_text(json.dumps(config))
        self.freeze_screen()

    def test_full_pipeline_plans_manual_quantity_without_account_mutation(self):
        before = self.portfolio.read_bytes()
        with patch.object(socket, "socket", side_effect=AssertionError("No network")):
            report = self.plan()
        plan = report["plans"][0]
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(plan["quantity"], 73)
        self.assertEqual(plan["modeled_entry_price"], D("98.54925"))
        self.assertEqual(plan["cash_required"], D("7201.28934525"))
        self.assertEqual(plan["planned_stop_loss"], D("495.35998725"))
        self.assertEqual(self.portfolio.read_bytes(), before)
        self.assertEqual(len(report["inputs"]), 5)
        self.assertFalse(report["portfolio_mutated"])
        self.assertFalse(report["execution_assumed"])
        self.assertFalse(report["strategy_evaluation_performed"])
        json.dumps(report, default=json_default, allow_nan=False)

    def test_two_candidates_share_one_portfolio_risk_budget_in_frozen_priority(self):
        self.add_second_candidate()
        report = self.plan()
        self.assertEqual([p["quantity"] for p in report["plans"]], [73, 15])
        self.assertLessEqual(report["draft_reservations"]["risk"], D("600"))
        snapshot = json.loads(self.portfolio.read_text())
        snapshot["candidate_priority"].reverse()
        self.portfolio.write_text(json.dumps(snapshot))
        reverse = self.plan()
        self.assertEqual([p["symbol"] for p in reverse["plans"]], ["SECOND", "LEADER"])
        self.assertEqual([p["quantity"] for p in reverse["plans"]], [73, 15])

    def test_missing_higher_priority_opening_does_not_allocate_unknown_cash_to_later_name(self):
        self.add_second_candidate()
        rows = self.openings.read_text().splitlines()
        self.openings.write_text(rows[0] + "\n" + rows[2] + "\n")
        report = self.plan()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual([p["decision"] for p in report["plans"]], ["INCOMPLETE", "INCOMPLETE"])
        self.assertEqual(report["draft_reservations"]["cash"], D("0"))

    def test_wrong_currency_adjusted_prices_and_future_priority_are_rejected(self):
        original = self.portfolio.read_text()
        for key, value in (("currency", "BRL"), ("price_basis", "total_return_proxy"), ("available_as_of", "2024-02-26")):
            config = json.loads(original); config[key] = value
            self.portfolio.write_text(json.dumps(config))
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.plan()
        self.portfolio.write_text(original)
        source = json.loads(self.setups.read_text())
        source["trend_screen"]["universe"]["currency"] = None
        self.setups.write_text(json.dumps(source))
        with self.assertRaisesRegex(ValueError, "currency"):
            self.plan()

    def test_calendar_cannot_be_replaced_after_screen_was_frozen(self):
        self.calendar.write_text(self.calendar.read_text() + "2024-02-27\n")
        with self.assertRaisesRegex(ValueError, "calendar differs"):
            self.plan()

    def test_opening_quote_cannot_include_same_day_high_low_or_close(self):
        self.openings.write_text(self.openings.read_text().replace("currency,open", "currency,open,close").replace("USD,98.5", "USD,98.5,120"))
        with self.assertRaises(ValueError):
            self.plan()

    def test_priority_must_cover_each_candidate_exactly_once(self):
        snapshot = json.loads(self.portfolio.read_text())
        snapshot["candidate_priority"] = []
        self.portfolio.write_text(json.dumps(snapshot))
        with self.assertRaisesRegex(ValueError, "each candidate"):
            self.plan()

    def test_incomplete_screen_cannot_create_draft_allocations(self):
        source = json.loads(self.setups.read_text()); source["status"] = "INCOMPLETE"
        self.setups.write_text(json.dumps(source))
        report = self.plan()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["plans"][0]["quantity"], 0)

    def test_future_trend_cache_cannot_be_combined_with_past_setup(self):
        source = json.loads(self.setups.read_text())
        source["trend_screen"]["as_of"] = "2024-02-26"
        self.setups.write_text(json.dumps(source))
        with self.assertRaisesRegex(ValueError, "same signal close"):
            self.plan()

    def test_candidate_must_match_its_frozen_m04_member_decision(self):
        source = json.loads(self.setups.read_text())
        member = next(r for r in source["trend_screen"]["results"] if r["symbol"] == "LEADER")
        member["technical_match"] = False
        self.setups.write_text(json.dumps(source))
        with self.assertRaisesRegex(ValueError, "M04 member decision"):
            self.plan()

    def test_cli_serializes_decimal_and_protects_all_five_inputs(self):
        output = self.root / "plans.json"
        result = subprocess.run(self.command(output), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text())["plans"][0]["quantity"], 73)
        for source in (self.setups, self.portfolio, self.openings, self.calendar, self.profile):
            original = source.read_bytes()
            result = subprocess.run(self.command(source), cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(source.read_bytes(), original)
        alias = self.root / "alias.json"; alias.hardlink_to(self.portfolio)
        result = subprocess.run(self.command(alias), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
