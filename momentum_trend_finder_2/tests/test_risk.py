"""Independent cash/risk arithmetic with invented positions and prices."""

from dataclasses import asdict, replace
from datetime import date, timedelta
from decimal import Decimal as D
import unittest

from mtf2.risk import CostModel, EntrySetup, Portfolio, Position, Reservations, RiskProfile, plan_entry


DAY = date(2024, 1, 2)
NEXT = DAY + timedelta(days=1)


def held(**changes):
    data = dict(symbol="HELD", security_id="held", issuer_id="issuer-held", quantity=100,
                entry_session=DAY-timedelta(days=1), entry_price="100", entry_fee="0",
                stop="98", mark="100", as_of=DAY, target=None, pending_exit=None)
    data.update(changes)
    return Position(**data)


class RiskTests(unittest.TestCase):
    def setUp(self):
        self.profile = RiskProfile("invented", ".01", "1", "1", ".1", 10, ".2", None, None)
        self.costs = CostModel("0", "0", "0")
        self.portfolio = Portfolio(DAY, "100000", ())
        self.setup = EntrySetup("DEMO", "demo", "issuer-demo", DAY, "99", "90", ".1")

    def plan(self, **changes):
        args = dict(opening_session=NEXT, opening_price="100", profile=self.profile, costs=self.costs)
        args.update(changes)
        return plan_entry(self.setup, self.portfolio, **args)

    def test_manual_risk_budget_and_integer_share_count(self):
        plan = self.plan()
        self.assertEqual(plan["quantity"], 100)
        self.assertEqual(plan["planned_stop_loss"], D("1000"))
        self.assertEqual(plan["cash_required"], D("10000"))
        self.assertEqual(plan["decision"], "DRAFT_PLAN")
        self.assertFalse(plan["executable"])
        self.assertFalse(plan["planned_loss_is_guaranteed"])

    def test_two_sided_slippage_and_fees_enter_share_risk(self):
        plan = self.plan(costs=CostModel("100", "100", "1"))
        self.assertEqual(plan["modeled_entry_price"], D("101"))
        self.assertEqual(plan["modeled_stop_fill"], D("89.1"))
        self.assertEqual(plan["quantity"], 72)
        self.assertEqual(plan["cash_required"], D("7345.72"))
        self.assertEqual(plan["planned_stop_loss"], D("995.672"))
        self.assertLessEqual(plan["planned_stop_loss"], plan["risk_budget"])

    def test_stop_is_not_tightened_to_force_eight_percent_distance(self):
        plan = self.plan(profile=replace(self.profile, max_stop_fraction=".08"))
        self.assertEqual(plan["quantity"], 0)
        self.assertIn("structural_stop_distance_exceeded", plan["reasons"])
        self.assertEqual(plan["initial_stop"], D("90"))

    def test_gap_below_pivot_and_above_extension_are_rejected(self):
        for price, reason in [("98", "opening_not_above_pivot"), ("110", "opening_extension_exceeded")]:
            with self.subTest(price=price):
                plan = self.plan(opening_price=price)
                self.assertEqual(plan["quantity"], 0)
                self.assertIn(reason, plan["reasons"])

    def test_extension_limit_is_checked_after_entry_slippage(self):
        self.setup = replace(self.setup, pivot="97", structural_low="95", max_extension=".05")
        plan = self.plan(opening_price="101.84", costs=CostModel("0", "5", "0"))
        self.assertIn("opening_extension_exceeded", plan["reasons"])

    def test_position_weight_caps_a_small_structural_stop(self):
        plan = self.plan(profile=replace(self.profile, max_position_fraction=".02"))
        self.assertEqual(plan["quantity"], 20)
        self.assertIn("position_weight", plan["binding_limits"])

    def test_existing_mark_to_stop_risk_uses_remaining_portfolio_capacity(self):
        self.portfolio = Portfolio(DAY, "90000", (held(),))
        self.assertEqual(self.portfolio.equity, D("100000"))
        self.assertEqual(self.portfolio.open_risk(self.costs), D("200"))
        plan = self.plan(profile=replace(self.profile, max_open_risk_fraction=".011"))
        self.assertEqual(plan["quantity"], 90)
        self.assertEqual(plan["remaining_portfolio_risk"], D("900"))

    def test_cash_and_gross_caps_prevent_leverage(self):
        self.portfolio = Portfolio(DAY, "1000", (held(quantity=990, stop="99"),))
        plan = self.plan(profile=replace(self.profile, risk_fraction=".2", max_open_risk_fraction=".5"))
        self.assertEqual(plan["quantity"], 10)
        self.assertLessEqual(plan["cash_required"], self.portfolio.cash)
        self.assertLessEqual(plan["notional"] + self.portfolio.gross, self.portfolio.equity)

    def test_position_count_and_existing_security_are_rejected(self):
        self.portfolio = Portfolio(DAY, "90000", (held(),))
        plan = self.plan(profile=replace(self.profile, max_positions=1))
        self.assertIn("position_count_limit", plan["reasons"])
        self.setup = replace(self.setup, security_id="held")
        self.assertIn("existing_security_no_additions", self.plan()["reasons"])

    def test_second_share_class_of_same_issuer_is_not_a_new_position_budget(self):
        self.portfolio = Portfolio(DAY, "90000", (held(),))
        self.setup = replace(self.setup, issuer_id="issuer-held")
        self.assertIn("existing_issuer_no_additions", self.plan()["reasons"])

    def test_pending_exit_or_unprocessed_stop_blocks_new_allocations(self):
        for position in (held(pending_exit="trend_invalidation"), held(mark="97")):
            self.portfolio = Portfolio(DAY, "90000", (position,))
            self.assertIn("unresolved_position_exit", self.plan()["reasons"])

    def test_sequential_reservations_do_not_reuse_cash_or_risk(self):
        profile = replace(self.profile, max_open_risk_fraction=".015")
        before = asdict(self.portfolio)
        first = self.plan(profile=profile)
        reserved = Reservations().reserve(first)
        self.setup = replace(self.setup, symbol="SECOND", security_id="second", issuer_id="issuer-second")
        second = self.plan(profile=profile, reservations=reserved)
        self.assertEqual((first["quantity"], second["quantity"]), (100, 50))
        reserved = reserved.reserve(second)
        self.setup = replace(self.setup, symbol="THIRD", security_id="third", issuer_id="issuer-third")
        third = self.plan(profile=profile, reservations=reserved)
        self.assertEqual(third["quantity"], 0)
        self.assertEqual(reserved.risk, D("1500"))
        self.assertEqual(asdict(self.portfolio), before)

    def test_reserved_issuer_cannot_be_bought_again(self):
        first = self.plan()
        reservation = Reservations().reserve(first)
        self.setup = replace(self.setup, security_id="other-class")
        self.assertIn("existing_issuer_no_additions", self.plan(reservations=reservation)["reasons"])

    def test_fees_can_consume_the_whole_budget(self):
        plan = self.plan(costs=CostModel("0", "0", "501"))
        self.assertEqual(plan["quantity"], 0)
        self.assertIn("insufficient_capacity_for_one_share", plan["reasons"])

    def test_target_is_optional_and_explicitly_price_risk_based(self):
        self.assertIsNone(self.plan()["target_price"])
        self.assertEqual(self.plan(profile=replace(self.profile, target_r_multiple="2"))["target_price"], D("120"))

    def test_snapshot_dates_and_identity_cannot_be_inferred(self):
        with self.assertRaises(ValueError):
            self.plan(opening_session=DAY)
        with self.assertRaises(ValueError):
            Portfolio(NEXT, "100", (held(),))
        with self.assertRaises(ValueError):
            Portfolio(DAY, "100", (held(), held()))
        with self.assertRaises(ValueError):
            replace(self.setup, issuer_id="")

    def test_invalid_money_limits_and_costs_are_rejected(self):
        for changes in ({"risk_fraction": True}, {"max_positions": True}, {"max_gross_fraction": ".5"},
                        {"max_stop_fraction": "NaN"}, {"trailing_fraction": "1"}, {"target_r_multiple": "0"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.profile, **changes)
        for args in (("-1", "0", "0"), ("0", "10000", "0"), ("0", "0", "Infinity")):
            with self.assertRaises(ValueError):
                CostModel(*args)
        with self.assertRaises(ValueError):
            Portfolio(DAY, "-1", ())


if __name__ == "__main__":
    unittest.main()
