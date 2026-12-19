"""Chronological integration, prefix invariance and manual cash-ledger checks."""

from copy import deepcopy
from datetime import date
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

from mtf2.engine_io import simulate_fixture_files


ROOT = Path(__file__).resolve().parents[1]
START = date(2024, 2, 23)
ENTRY = date(2024, 2, 26)
TRAIL = date(2024, 2, 27)
END = date(2024, 2, 28)


class ChronologicalEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        spec = importlib.util.spec_from_file_location("invented_engine", ROOT / "examples/synthetic/generate_engine.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch("builtins.print"):
            module.generate(self.root)
        self.prices = self.root / "panel.csv"
        self.calendar = self.root / "sessions.csv"
        self.fixture = self.root / "fixture.json"
        self.trend = self.root / "trend.json"
        self.vcp = self.root / "vcp.json"
        self.risk = self.root / "risk.json"
        self.engine = self.root / "engine.json"
        for path, source in [(self.trend, "minervini_2013_research_draft.json"),
                             (self.vcp, "vcp_geometry_research_draft.json"),
                             (self.risk, "risk_execution_research_draft.json"),
                             (self.engine, "engine_synthetic_research_draft.json")]:
            path.write_bytes((ROOT / "configs" / source).read_bytes())

    def run_engine(self, *, start=START, end=END):
        return simulate_fixture_files(self.prices, fixture_path=self.fixture, calendar_path=self.calendar,
            profile_path=self.trend, vcp_profile_path=self.vcp, risk_profile_path=self.risk,
            engine_profile_path=self.engine, start=start, end=end)

    def mutate_rows(self, transform):
        rows = list(csv.DictReader(io.StringIO(self.prices.read_text())))
        result = transform(rows)
        with self.prices.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows if result is None else result)

    def update_fixture(self, transform):
        value = json.loads(self.fixture.read_text());transform(value)
        self.fixture.write_text(json.dumps(value))

    def update_profile(self, path, **changes):
        value = json.loads(path.read_text());value["parameters"].update(changes)
        path.write_text(json.dumps(value))

    def command(self, output):
        return [sys.executable, "-m", "mtf2", "simulate-synthetic", str(self.prices),
            "--fixture", str(self.fixture), "--calendar", str(self.calendar),
            "--profile", str(self.trend), "--vcp-profile", str(self.vcp),
            "--risk-profile", str(self.risk), "--engine-profile", str(self.engine),
            "--start", str(START), "--end", str(END), "--output", str(output)]

    def initial_holding(self, symbol, *, quantity=10, mark="96", stop="90", pending=None, as_of="2024-02-22"):
        return {"symbol": symbol, "security_id": "synthetic:"+symbol,
                "issuer_id": "synthetic:issuer:"+symbol, "quantity": quantity,
                "entry_session": "2024-02-20", "entry_price": "90" if symbol == "LEADER" else "60",
                "entry_fee": "0", "stop": stop, "mark": mark, "as_of": as_of,
                "target": None, "pending_exit": pending}

    def test_manual_entry_trailing_gap_and_final_cash_conservation(self):
        report = self.run_engine()
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(report["events"]), 2)
        entry, exit_event = report["events"]
        self.assertEqual(entry["session"], ENTRY)
        self.assertEqual(entry["signal_session"], START)
        self.assertEqual(entry["quantity"], 73)
        self.assertEqual(entry["cash_debit"], D("7201.28934525"))
        self.assertEqual(exit_event["session"], END)
        self.assertEqual(exit_event["trade"]["fill_price"], D("94.95250"))
        self.assertEqual(exit_event["trade"]["net_pnl"], D("-276.68837775"))
        self.assertEqual(report["final_portfolio"].cash, D("99723.31162225"))
        self.assertEqual(report["final_portfolio"].positions, ())
        self.assertEqual(report["final_portfolio"].cash-D("100000"), exit_event["trade"]["net_pnl"])
        self.assertFalse(report["market_backtest_performed"])
        self.assertFalse(report["economic_certification"])
        self.assertTrue(report["synthetic_simulation_performed"])

    def test_manual_marked_equity_and_trailing_becomes_active_next_day(self):
        states = {s["session"]: s for s in self.run_engine()["daily_states"]}
        self.assertEqual(states[ENTRY]["cash"], D("92798.71065475"))
        self.assertEqual(states[ENTRY]["equity"], D("100025.71065475"))
        self.assertEqual(states[TRAIL]["equity"], D("100755.71065475"))
        self.assertEqual(states[TRAIL]["positions"][0].stop, D("99"))
        self.assertEqual(states[ENTRY]["positions"][0].stop, D("92"))

    def test_a_shorter_run_preserves_the_complete_prefix(self):
        full = self.run_engine()
        short = self.run_engine(end=ENTRY)
        self.assertEqual(short["daily_states"], [s for s in full["daily_states"] if s["session"] <= ENTRY])
        self.assertEqual(short["daily_plans"], [s for s in full["daily_plans"] if s["session"] <= ENTRY])
        self.assertEqual(short["events"], [s for s in full["events"] if s["session"] <= ENTRY])
        self.assertEqual(short["signals"], [s for s in full["signals"] if s["session"] <= ENTRY])

    def test_current_high_low_close_cannot_change_opening_entry_quantity(self):
        before = self.run_engine()
        def change(rows):
            for r in rows:
                if r["symbol"] == "LEADER" and r["date"] == str(ENTRY):
                    r.update(high="104", low="91", close="103")
        self.mutate_rows(change)
        after = self.run_engine()
        before_plan = next(x for x in before["daily_plans"] if x["session"] == ENTRY)
        after_plan = next(x for x in after["daily_plans"] if x["session"] == ENTRY)
        self.assertEqual(before_plan, after_plan)
        self.assertNotEqual(before["events"], after["events"])

    def test_future_prices_do_not_change_a_past_run(self):
        before = self.run_engine(end=ENTRY)
        def change(rows):
            for row in rows:
                if row["date"] > str(ENTRY):
                    row.update(open="1000000", high="2000000", low="1", close="1500000", volume="999999")
        self.mutate_rows(change)
        after = self.run_engine(end=ENTRY)
        for key in ("daily_states", "events", "daily_plans", "signals", "final_portfolio"):
            self.assertEqual(before[key], after[key])

    def test_open_gap_cancels_entry_instead_of_filling_at_pivot(self):
        def change(rows):
            for row in rows:
                if row["symbol"] == "LEADER" and row["date"] == str(ENTRY):
                    row.update(open="105", high="106", low="104", close="105")
        self.mutate_rows(change)
        report = self.run_engine(end=ENTRY)
        self.assertEqual(report["events"], [])
        self.assertEqual(report["final_portfolio"].cash, D("100000"))
        self.assertIn("opening_extension_exceeded", report["daily_plans"][-1]["plans"][0]["reasons"])

    def test_no_forced_final_sale_or_cash_profit_from_an_open_position(self):
        report = self.run_engine(end=TRAIL)
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(len(report["final_portfolio"].positions), 1)
        self.assertEqual(report["final_portfolio"].cash, D("92798.71065475"))
        self.assertGreater(report["final_portfolio"].equity, report["final_portfolio"].cash)

    def test_ambiguous_day_is_not_partially_committed(self):
        self.update_profile(self.risk, target_r_multiple="2")
        def change(rows):
            for row in rows:
                if row["symbol"] == "LEADER" and row["date"] == str(TRAIL):
                    row.update(open="100", high="115", low="90", close="109")
        self.mutate_rows(change)
        report = self.run_engine()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["uncommitted_session"], TRAIL)
        self.assertEqual(report["final_portfolio"].as_of, ENTRY)
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(report["issues"][-1]["code"], "exit_chronology_unresolved")

    def test_missing_held_bar_is_not_replaced_by_last_price(self):
        self.mutate_rows(lambda rows: [r for r in rows if not (r["symbol"] == "LEADER" and r["date"] == str(TRAIL))])
        report = self.run_engine()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["final_portfolio"].as_of, ENTRY)
        self.assertEqual(report["issues"][-1]["code"], "held_or_candidate_bar_missing")

    def test_missing_universe_halts_without_forward_fill(self):
        self.update_fixture(lambda f: f.update(universes=[u for u in f["universes"] if u["as_of"] != str(TRAIL)]))
        report = self.run_engine()
        self.assertEqual(report["issues"][-1]["code"], "universe_missing")
        self.assertEqual(report["final_portfolio"].as_of, ENTRY)

    def test_zero_volume_keeps_last_resolved_state(self):
        def change(rows):
            for row in rows:
                if row["symbol"] == "LEADER" and row["date"] == str(TRAIL):row["volume"] = "0"
        self.mutate_rows(change)
        report = self.run_engine()
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["final_portfolio"].as_of, ENTRY)

    def test_universe_exit_does_not_automatically_liquidate_a_held_security(self):
        def remove(fixture):
            for universe in fixture["universes"]:
                if universe["as_of"] >= str(ENTRY):
                    universe["members"] = [m for m in universe["members"] if m["symbol"] != "LEADER"]
                    universe["allocation_priority"].remove("synthetic:LEADER")
        self.update_fixture(remove)
        report = self.run_engine(end=ENTRY)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["final_portfolio"].positions[0].symbol, "LEADER")
        self.update_profile(self.engine, exit_on_known_trend_failure=True)
        report = self.run_engine(end=ENTRY)
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["issues"][-1]["code"], "held_trend_decision_unknown")

    def test_known_seed_close_failure_can_only_exit_at_next_open(self):
        def seed(fixture):
            fixture["initial_portfolio"]["positions"] = [self.initial_holding("FLAT", mark="60", stop="55")]
        self.update_fixture(seed)
        self.update_profile(self.engine, exit_on_known_trend_failure=True)
        report = self.run_engine(end=START)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(report["events"][0]["session"], START)
        self.assertEqual(report["events"][0]["trade"]["reason"], "prior_close:trend_invalidation")

    def test_same_day_opening_exit_proceeds_do_not_finance_entries(self):
        def seed(fixture):
            fixture["initial_portfolio"] = {"as_of": str(START), "cash": "100", "positions": [
                self.initial_holding("FLAT", mark="60", stop="59", as_of=str(START))]}
        self.update_fixture(seed)
        def gap(rows):
            for row in rows:
                if row["symbol"] == "FLAT" and row["date"] == str(ENTRY):
                    row.update(open="58", high="60", low="57", close="59")
        self.mutate_rows(gap)
        self.update_profile(self.risk, risk_fraction=".5", max_open_risk_fraction="1", max_position_fraction="1")
        report = self.run_engine(start=ENTRY, end=ENTRY)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["daily_plans"][0]["plans"][0]["quantity"], 1)
        self.assertGreater(report["final_portfolio"].cash, D("500"))
        self.assertEqual([e["kind"] for e in report["events"]], ["MODELED_ENTRY", "MODELED_EXIT"])

    def test_known_pending_exit_keeps_the_existing_m06_allocation_block(self):
        def seed(fixture):
            fixture["initial_portfolio"] = {"as_of": str(START), "cash": "100", "positions": [
                self.initial_holding("FLAT", mark="60", stop="55", pending="known_close_decision", as_of=str(START))]}
        self.update_fixture(seed)
        report = self.run_engine(start=ENTRY, end=ENTRY)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["daily_plans"][0]["plans"][0]["quantity"], 0)
        self.assertIn("unresolved_position_exit", report["daily_plans"][0]["plans"][0]["reasons"])
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(report["events"][0]["kind"], "MODELED_EXIT")

    def test_initial_holding_does_not_receive_a_duplicate_addition(self):
        self.update_fixture(lambda f: f["initial_portfolio"].update(positions=[self.initial_holding("LEADER")]))
        report = self.run_engine(end=ENTRY)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["events"], [])
        self.assertEqual(report["final_portfolio"].positions[0].quantity, 10)
        self.assertIn("existing_security_no_additions", report["daily_plans"][-1]["plans"][0]["reasons"])

    def test_two_candidates_share_the_same_reservations_in_declared_order(self):
        def duplicate(fixture):
            fixture["securities"]["SECOND"] = {"security_id": "synthetic:SECOND", "issuer_id": "synthetic:issuer:SECOND"}
            for universe in fixture["universes"]:
                universe["members"].append({"symbol": "SECOND", "security_id": "synthetic:SECOND"})
                universe["allocation_priority"].insert(0, "synthetic:SECOND")
        self.update_fixture(duplicate)
        def clone(rows):
            return rows + [dict(r, symbol="SECOND", security_id="synthetic:SECOND") for r in rows if r["symbol"] == "LEADER"]
        self.mutate_rows(clone)
        self.update_profile(self.risk, max_open_risk_fraction=".006")
        report = self.run_engine(end=ENTRY)
        plans = report["daily_plans"][-1]
        self.assertEqual([p["symbol"] for p in plans["plans"]], ["SECOND", "LEADER"])
        self.assertEqual([p["quantity"] for p in plans["plans"]], [73, 15])
        self.assertLessEqual(plans["reservations"]["risk"], D("600"))
        self.assertEqual(len(report["final_portfolio"].positions), 2)

    def test_only_synthetic_fixtures_and_supported_events_are_allowed(self):
        original = self.fixture.read_text()
        for changes in ({"data_kind": "market"}, {"price_basis": "total_return_proxy"}, {"corporate_events": [{"type": "split"}]}):
            value = json.loads(original);value.update(changes);self.fixture.write_text(json.dumps(value))
            with self.subTest(changes=changes), self.assertRaises(ValueError):self.run_engine()
        self.fixture.write_text(original)

    def test_future_universe_availability_is_rejected(self):
        def change(fixture):fixture["universes"][0]["available_as_of"] = str(END)
        self.update_fixture(change)
        with self.assertRaises(ValueError):self.run_engine()

    def test_mixed_quote_identity_and_unprocessed_seed_stop_are_rejected(self):
        original = self.prices.read_text()
        self.prices.write_text(original.replace("synthetic:LEADER", "other-security", 1))
        with self.assertRaises(ValueError):self.run_engine()
        self.prices.write_text(original)
        self.update_fixture(lambda f: f["initial_portfolio"].update(positions=[self.initial_holding("LEADER", stop="97")]))
        with self.assertRaisesRegex(ValueError, "unprocessed active-stop"):self.run_engine()

    def test_network_is_unused_and_inputs_are_not_mutated(self):
        before = {p: p.read_bytes() for p in (self.prices, self.fixture, self.calendar, self.risk)}
        with patch.object(socket, "socket", side_effect=AssertionError("No network")):
            report = self.run_engine()
        self.assertEqual(report["status"], "PASS")
        for path, raw in before.items():self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(len(report["inputs"]), 7)

    def test_cli_outputs_ledger_and_protects_all_seven_inputs(self):
        output = self.root / "ledger.json"
        result = subprocess.run(self.command(output), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text())["report_kind"], "synthetic_chronological_portfolio")
        for source in (self.prices, self.fixture, self.calendar, self.trend, self.vcp, self.risk, self.engine):
            before = source.read_bytes()
            result = subprocess.run(self.command(source), cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(source.read_bytes(), before)
        alias = self.root / "alias.json";alias.hardlink_to(self.fixture)
        result = subprocess.run(self.command(alias), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

    def test_cli_refuses_a_market_labeled_fixture(self):
        self.update_fixture(lambda f: f.update(data_kind="market"))
        output = self.root / "must_not_exist.json"
        result = subprocess.run(self.command(output), cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
