"""Chronological integration; observed runs enter through a frozen diagnostic adapter."""

from dataclasses import asdict, dataclass, replace
from datetime import date

from .exits import observe_exit_bar
from .risk import (CostModel, EntrySetup, Portfolio, Position, Reservations, RiskProfile,
                   ZERO, decimal_value, plan_entry)
from .screen import TrendProfile, _history
from .vcp import VcpProfile, scan_universe_setups


@dataclass(frozen=True)
class EngineProfile:
    profile_id: str
    exit_on_known_trend_failure: bool

    def __post_init__(self):
        if not isinstance(self.profile_id, str) or not self.profile_id.strip():
            raise ValueError("Engine profile identity is required")
        if type(self.exit_on_known_trend_failure) is not bool:
            raise ValueError("Declare whether known close-time trend failure schedules an exit")


def simulate_synthetic_portfolio(histories, *, sessions, universe_by_date, securities,
                                 initial_portfolio, start, end, trend_profile, vcp_profile,
                                 risk_profile, costs, engine_profile, data_kind):
    """Integrate signals, next-open plans, old stops, close decisions and a cash ledger."""
    if data_kind != "synthetic":
        raise ValueError("Market backtests are disabled: this engine accepts synthetic data only")
    return _simulate_portfolio(histories, sessions=sessions, universe_by_date=universe_by_date,
        securities=securities, initial_portfolio=initial_portfolio, start=start, end=end,
        trend_profile=trend_profile, vcp_profile=vcp_profile, risk_profile=risk_profile,
        costs=costs, engine_profile=engine_profile, data_kind=data_kind)


def _simulate_portfolio(histories, *, sessions, universe_by_date, securities,
                        initial_portfolio, start, end, trend_profile, vcp_profile,
                        risk_profile, costs, engine_profile, data_kind, unresolved_setups="halt"):
    """Shared core. Observed files must pass diagnostic.run_frozen_diagnostic first."""
    if data_kind not in ("synthetic", "market"):
        raise ValueError("Unknown data kind")
    if unresolved_setups not in ("halt", "no_entry_and_log"):
        raise ValueError("Declare the frozen entry-uncertainty policy")
    if (not isinstance(initial_portfolio, Portfolio) or not isinstance(trend_profile, TrendProfile)
            or not isinstance(vcp_profile, VcpProfile) or not isinstance(risk_profile, RiskProfile)
            or not isinstance(costs, CostModel) or not isinstance(engine_profile, EngineProfile)):
        raise ValueError("Explicit typed initial state and research profiles are required")
    days = list(sessions)
    if (any(type(d) is not date for d in days) or days != sorted(set(days))
            or type(start) is not date or type(end) is not date or start > end
            or start not in days or end not in days or days.index(start) == 0
            or initial_portfolio.as_of != days[days.index(start)-1]):
        raise ValueError("Scope and initial close must match consecutive reference sessions")
    if not isinstance(histories, dict) or not isinstance(universe_by_date, dict) or not isinstance(securities, dict):
        raise ValueError("Provide dated universes and a stable security registry")
    registry = {}
    identity_seen = set()
    for symbol, metadata in securities.items():
        if (not isinstance(symbol, str) or not symbol.strip() or not isinstance(metadata, dict)
                or set(metadata) != {"security_id", "issuer_id"}
                or any(not isinstance(v, str) or not v.strip() for v in metadata.values())):
            raise ValueError("Declare stable symbol, security and issuer identities")
        if metadata["security_id"] in identity_seen:
            raise ValueError("Duplicate registered security identity")
        registry[symbol] = dict(metadata)
        identity_seen.add(metadata["security_id"])
    for position in initial_portfolio.positions:
        if registry.get(position.symbol) != {"security_id": position.security_id, "issuer_id": position.issuer_id}:
            raise ValueError("Initial holding identity differs from the security registry")

    # Prefix validation deliberately ignores observations beyond this run's end.
    histories = {symbol: tuple(histories.get(symbol, ())) for symbol in registry}
    history_index = {symbol: _history(histories[symbol], set(days), end) for symbol in registry}
    state = initial_portfolio
    for position in state.positions:
        observed = history_index[position.symbol].get(state.as_of)
        if observed is None or decimal_value(observed.close, positive=True) != position.mark:
            raise ValueError("Initial position mark does not match its declared closing session")
        if position.mark <= position.stop:
            raise ValueError("Initial state contains an unprocessed active-stop breach")
    market = data_kind == "market"
    report = {"schema_version": 1, "report_kind": "limited_market_diagnostic" if market else "synthetic_chronological_portfolio",
              "data_kind": data_kind, "status": "PASS", "start": start, "end": end,
              "methodology_status": "frozen_diagnostic_only" if market else "draft_not_approved_for_market_backtesting",
              "profiles": {"trend": asdict(trend_profile), "vcp": asdict(vcp_profile),
                           "risk": asdict(risk_profile), "costs": asdict(costs), "engine": asdict(engine_profile)},
              "initial_portfolio": initial_portfolio, "final_portfolio": initial_portfolio,
              "daily_states": [], "daily_plans": [], "signals": [], "events": [],
              "unresolved_setup_policy": unresolved_setups, "unresolved_setup_observations": [],
              "issues": [], "synthetic_simulation_performed": not market,
              "market_backtest_performed": market, "strategy_evaluation_performed": market,
              "economic_certification": False, "financial_orders_sent": False,
              "ordering": ["prior-close signals and budgets", "opening-only entry plans",
                           "old stop/target and pending exits", "closing marks and next-session stop decisions",
                           "current-close signals for the following session"],
              "limitations": ["Only event-free raw-price, single-currency, integer-long panels are accepted",
                              "Opening exits and intraday proceeds cannot finance entries in the same session",
                              "Entry budgets use frozen prior-close equity and marks, not an opening revaluation",
                              "No forced final liquidation, dividends, corporate actions, leverage, FX or automatic partial policy",
                              "Daily stop/target ambiguity stops before committing the unresolved session",
                              "A diagnostic is not an original-baseline reproduction or evidence of economic edge"]}

    def halt(day, reason, *, details=None, failed=False):
        report["status"] = "FAIL" if failed else "INCOMPLETE"
        report["issues"].append({"session": day, "code": reason, "details": details})
        report["uncommitted_session"] = day
        report["final_portfolio"] = state
        return report

    def close_signal(day):
        universe = universe_by_date.get(day)
        if universe is None:
            return None, "universe_missing"
        if (not isinstance(universe, dict) or universe.get("data_kind") != data_kind
                or universe.get("price_basis") != "raw" or not isinstance(universe.get("currency"), str)
                or not universe["currency"].strip()):
            raise ValueError("Each universe must declare the run's data kind, raw prices and a currency")
        members = universe.get("members")
        if not isinstance(members, list) or not members:
            raise ValueError("Explicit dated universe members are required")
        for member in members:
            if (not isinstance(member, dict) or member.get("symbol") not in registry
                    or member.get("security_id") != registry[member["symbol"]]["security_id"]):
                raise ValueError("Dated universe member differs from stable security identity")
        priority = universe.get("allocation_priority")
        expected = {m["security_id"] for m in members}
        if (not isinstance(priority, list) or any(not isinstance(x, str) for x in priority)
                or len(priority) != len(set(priority)) or set(priority) != expected):
            raise ValueError("Priority known at the close must include each universe member exactly once")
        signal = scan_universe_setups(histories, sessions=days, as_of=day, universe=universe,
                                      trend_profile=trend_profile, profile=vcp_profile)
        if signal["status"] != "PASS":
            if unresolved_setups == "halt" or signal["trend_screen"]["status"] != "PASS":
                return signal, "close_screen_incomplete"
            # Unknown pattern evidence cannot create an entry. Missing trend/RS
            # data still halt; held-position execution ambiguity also still halts.
            unknown = [r["security_id"] for r in signal["results"]
                       if r["vcp"]["status"] != "PASS" or r["entry_candidate"] is None]
            report["unresolved_setup_observations"].append({"session": day,
                "security_ids": unknown, "policy": "No new entry without affirmative evidence"})
        return signal, None

    def ordered_candidates(signal, day):
        by_id = {row["security_id"]: row for row in signal["results"]
                 if row["entry_candidate"] is True and row["vcp"]["status"] == "PASS"}
        return [by_id[identity] for identity in universe_by_date[day]["allocation_priority"] if identity in by_id]

    prior_signal, issue = close_signal(state.as_of)
    if issue:
        return halt(state.as_of, issue, details=prior_signal)
    if engine_profile.exit_on_known_trend_failure:
        seed_technical = {row["security_id"]: row["technical_match"] for row in prior_signal["results"]}
        positions = []
        for position in state.positions:
            known = seed_technical.get(position.security_id)
            if known is None:
                return halt(state.as_of, "seed_held_trend_decision_unknown", details=position.security_id)
            positions.append(replace(position, pending_exit=position.pending_exit or "trend_invalidation")
                             if known is False else position)
        state = Portfolio(state.as_of, state.cash, tuple(positions))
    currency = universe_by_date[state.as_of]["currency"]
    report["currency"] = currency
    report["signals"].append({"session": state.as_of, "screen": prior_signal})
    report["daily_states"].append({"session": state.as_of, "seed": True, "cash": state.cash,
                                   "gross": state.gross, "equity": state.equity, "positions": state.positions})
    pending = ordered_candidates(prior_signal, state.as_of)

    for day in days[days.index(start):days.index(end)+1]:
        required = {p.symbol for p in state.positions} | {row["symbol"] for row in pending}
        missing = sorted(symbol for symbol in required if day not in history_index[symbol])
        if missing:
            return halt(day, "held_or_candidate_bar_missing", details=missing)

        # Only opening prices cross this boundary. Current highs/lows/closes and
        # future exit proceeds cannot influence allocation or entry quantity.
        reservations = Reservations()
        plans, new_positions, day_events = [], [], []
        for row in pending:
            identity = registry[row["symbol"]]
            setup = EntrySetup(row["symbol"], row["security_id"], identity["issuer_id"], state.as_of,
                               row["vcp"]["setup"]["pivot"], row["vcp"]["setup"]["final_low"],
                               row["vcp"]["profile"]["max_breakout_extension"])
            plan = plan_entry(setup, state, opening_session=day,
                              opening_price=history_index[row["symbol"]][day].open,
                              profile=risk_profile, costs=costs, reservations=reservations)
            plans.append(plan)
            reservations = reservations.reserve(plan)
            if plan["decision"] == "DRAFT_PLAN":
                position = Position(setup.symbol, setup.security_id, setup.issuer_id, plan["quantity"],
                                    day, plan["modeled_entry_price"], plan["modeled_entry_fee"],
                                    plan["initial_stop"], plan["modeled_entry_price"], None,
                                    plan["target_price"], None)
                new_positions.append(position)
                day_events.append({"session": day, "kind": "MODELED_ENTRY", "symbol": setup.symbol,
                                   "security_id": setup.security_id, "quantity": position.quantity,
                                   "fill_price": position.entry_price, "fee": position.entry_fee,
                                   "cash_debit": plan["cash_required"], "signal_session": setup.signal_session})

        current_signal, issue = close_signal(day)
        if issue:
            return halt(day, issue, details=current_signal)
        if universe_by_date[day]["currency"] != currency:
            raise ValueError("Currency changes require a separate FX/event model")
        technical = {row["security_id"]: row["technical_match"] for row in current_signal["results"]}
        cash = state.cash - reservations.cash
        survivors = []
        for position in state.positions + tuple(new_positions):
            observation = observe_exit_bar(position, history_index[position.symbol][day], sessions=days,
                                           profile=risk_profile, costs=costs, trend_failed=False)
            if observation["status"] != "PASS":
                return halt(day, "exit_chronology_unresolved", details={"symbol": position.symbol, "observation": observation})
            if observation["decision"] == "EXIT":
                cash += observation["cash_credit"]
                day_events.append({"session": day, "kind": "MODELED_EXIT", "symbol": position.symbol,
                                   "security_id": position.security_id, "trade": observation["trade"]})
            else:
                updated = observation["new_position"]
                if engine_profile.exit_on_known_trend_failure:
                    known = technical.get(position.security_id)
                    if known is None:
                        return halt(day, "held_trend_decision_unknown", details=position.security_id)
                    if known is False:
                        updated = replace(updated, pending_exit="trend_invalidation")
                survivors.append(updated)
        if cash < ZERO:
            return halt(day, "cash_below_zero", failed=True)
        next_state = Portfolio(day, cash, tuple(survivors))
        exit_credit = sum((event["trade"]["cash_credit"] for event in day_events if event["kind"] == "MODELED_EXIT"), ZERO)
        if next_state.cash != state.cash - reservations.cash + exit_credit:
            return halt(day, "cash_conservation_failed", failed=True)

        # Commit only a fully resolved session. Otherwise the previous state and
        # committed event ledger remain untouched.
        state = next_state
        report["events"].extend(day_events)
        report["daily_plans"].append({"session": day, "plans": plans, "reservations": asdict(reservations)})
        report["daily_states"].append({"session": day, "seed": False, "cash": state.cash,
                                       "gross": state.gross, "equity": state.equity, "positions": state.positions})
        report["signals"].append({"session": day, "screen": current_signal})
        report["final_portfolio"] = state
        pending = ordered_candidates(current_signal, day)
    report["pending_candidates_at_end"] = [row["security_id"] for row in pending]
    return report
