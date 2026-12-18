"""Negative controls for execution chronology and conservation of lot cash."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D
import unittest

from mtf2.exits import close_lot, observe_exit_bar
from mtf2.risk import CostModel, Position, RiskProfile
from mtf2.screen import Bar


DAY = date(2024, 1, 2)
NEXT = DAY + timedelta(days=1)
LATER = NEXT + timedelta(days=1)


class ExitTests(unittest.TestCase):
    def setUp(self):
        self.position = Position("DEMO", "demo", "issuer-demo", 10, DAY-timedelta(days=1),
                                 "100", "1", "90", "100", DAY, None, None)
        self.costs = CostModel("0", "0", "0")
        self.profile = RiskProfile("invented", ".01", "1", "1", ".1", 10, ".2", None, None)
        self.days = [DAY-timedelta(days=1), DAY, NEXT, LATER]

    def observe(self, bar, **changes):
        params = dict(sessions=self.days, profile=self.profile, costs=self.costs, trend_failed=False)
        params.update(changes)
        return observe_exit_bar(self.position, bar, **params)

    def test_gap_stop_uses_opening_price_instead_of_guaranteeing_stop_price(self):
        result = self.observe(Bar(NEXT, 85, 95, 80, 94, 1000))
        self.assertEqual(result["trade"]["fill_price"], D("85"))
        self.assertEqual(result["trade"]["net_pnl"], D("-151"))
        self.assertEqual(result["trade"]["reason"], "gap_or_open_at_stop")
        self.assertIsNone(result["new_position"])

    def test_intraday_stop_and_its_execution_costs_are_distinct(self):
        result = self.observe(Bar(NEXT, 100, 105, 89, 104, 1000), costs=CostModel("10", "100", "0"))
        self.assertEqual(result["trade"]["fill_price"], D("89.1"))
        self.assertEqual(result["trade"]["net_pnl"], D("-110.891"))
        self.assertFalse(result["financial_orders_sent"])

    def test_stop_touch_and_open_at_stop_are_inclusive(self):
        for bar in (Bar(NEXT, 100, 105, 90, 102, 1000), Bar(NEXT, 90, 105, 90, 102, 1000)):
            self.assertEqual(self.observe(bar)["trade"]["fill_price"], D("90"))

    def test_stop_and_target_in_same_bar_are_unresolved(self):
        self.position = replace(self.position, target="110")
        result = self.observe(Bar(NEXT, 100, 115, 85, 103, 1000))
        self.assertEqual(result["decision"], "AMBIGUOUS_STOP_AND_TARGET")
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIsNone(result["cash_credit"])
        self.assertEqual(result["new_position"], self.position)

    def test_opening_gap_determines_first_event_before_later_daily_range(self):
        self.position = replace(self.position, target="110")
        stopped = self.observe(Bar(NEXT, 85, 115, 80, 100, 1000))
        self.assertEqual(stopped["trade"]["fill_price"], D("85"))
        target = self.observe(Bar(NEXT, 120, 125, 85, 100, 1000))
        self.assertEqual(target["trade"]["fill_price"], D("110"))

    def test_limit_target_is_not_filled_below_limit_by_market_slippage(self):
        self.position = replace(self.position, target="110")
        result = self.observe(Bar(NEXT, 100, 111, 95, 108, 1000), costs=CostModel("10", "100", "0"))
        self.assertEqual(result["trade"]["fill_price"], D("110"))
        self.assertEqual(result["trade"]["net_pnl"], D("97.9"))

    def test_new_trailing_stop_cannot_hit_earlier_low_of_the_same_bar(self):
        profile = replace(self.profile, trailing_fraction=".1")
        result = self.observe(Bar(NEXT, 100, 120, 95, 119, 1000), profile=profile)
        self.assertEqual(result["decision"], "HOLD")
        self.assertEqual(result["active_stop"], D("90"))
        self.assertEqual(result["next_stop"], D("108"))
        self.position = result["new_position"]
        next_result = self.observe(Bar(LATER, 107, 110, 104, 105, 1000), profile=profile)
        self.assertEqual(next_result["trade"]["fill_price"], D("107"))

    def test_trailing_stop_never_moves_down(self):
        self.position = replace(self.position, stop="98")
        result = self.observe(Bar(NEXT, 100, 105, 99, 102, 1000), profile=replace(self.profile, trailing_fraction=".1"))
        self.assertEqual(result["next_stop"], D("98"))

    def test_trailing_level_already_above_close_schedules_next_open_exit(self):
        profile = replace(self.profile, trailing_fraction=".1")
        result = self.observe(Bar(NEXT, 100, 120, 95, 100, 1000), profile=profile)
        self.assertEqual(result["decision"], "HOLD")
        self.assertEqual(result["pending_exit"], "trailing_level_breached_at_close")
        self.assertIsNone(result["cash_credit"])
        self.position = result["new_position"]
        later = self.observe(Bar(LATER, 103, 104, 100, 102, 1000), profile=profile)
        self.assertEqual(later["trade"]["fill_price"], D("103"))

    def test_close_trend_failure_cannot_exit_at_earlier_open(self):
        result = self.observe(Bar(NEXT, 100, 105, 95, 101, 1000), trend_failed=True)
        self.assertEqual(result["decision"], "HOLD")
        self.assertEqual(result["pending_exit"], "trend_invalidation")
        self.position = result["new_position"]
        later = self.observe(Bar(LATER, 96, 103, 95, 100, 1000))
        self.assertEqual(later["trade"]["fill_price"], D("96"))

    def test_zero_volume_does_not_assume_exit_or_advance_state(self):
        result = self.observe(Bar(NEXT, 85, 95, 80, 94, 0))
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIsNone(result["cash_credit"])
        self.assertEqual(result["new_position"], self.position)

    def test_partial_sales_conserve_cash_entry_fees_and_remaining_quantity(self):
        position = replace(self.position, entry_fee="10")
        costs = CostModel("100", "0", "2")
        first = close_lot(position, quantity=4, session=NEXT, reference_price="110", costs=costs, reason="explicit_partial", limit=True)
        second = close_lot(first["remaining_position"], quantity=6, session=NEXT, reference_price="90", costs=costs, reason="explicit_remainder", limit=True)
        self.assertEqual(first["remaining_position"].entry_fee, D("6"))
        self.assertEqual(first["net_pnl"], D("29.6"))
        self.assertEqual(second["net_pnl"], D("-73.4"))
        self.assertEqual(first["entry_fee_allocated"] + second["entry_fee_allocated"], D("10"))
        self.assertEqual(first["cash_credit"] + second["cash_credit"] - D("1010"), first["net_pnl"] + second["net_pnl"])
        self.assertIsNone(second["remaining_position"])
        with self.assertRaises(ValueError):
            close_lot(first["remaining_position"], quantity=7, session=NEXT, reference_price="100", costs=costs, reason="oversell")

    def test_no_fractional_short_or_oversold_quantities(self):
        for qty in (0, -1, 11, 1.5, True):
            with self.subTest(qty=qty), self.assertRaises(ValueError):
                close_lot(self.position, quantity=qty, session=NEXT, reference_price="100", costs=self.costs, reason="test")

    def test_repeated_skipped_or_future_state_sessions_are_rejected(self):
        for day in (DAY, LATER):
            with self.assertRaises(ValueError):
                self.observe(Bar(day, 100, 105, 95, 101, 1000))

    def test_initial_stop_can_act_on_modeled_open_entry_day(self):
        self.position = replace(self.position, entry_session=NEXT, as_of=None, entry_fee="0")
        result = self.observe(Bar(NEXT, 100, 102, 89, 91, 1000))
        self.assertEqual(result["trade"]["fill_price"], D("90"))
        self.assertEqual(result["trade"]["net_pnl"], D("-100"))

    def test_unprocessed_entry_cannot_claim_an_unmodeled_intraday_fill(self):
        self.position = replace(self.position, entry_session=NEXT, as_of=None, entry_price="101", entry_fee="0")
        with self.assertRaises(ValueError):
            self.observe(Bar(NEXT, 100, 105, 95, 101, 1000))

    def test_future_calendar_extension_does_not_change_single_bar_decision(self):
        bar = Bar(NEXT, 100, 105, 95, 101, 1000)
        self.assertEqual(self.observe(bar), self.observe(bar, sessions=self.days + [LATER+timedelta(days=1)]))


if __name__ == "__main__":
    unittest.main()
