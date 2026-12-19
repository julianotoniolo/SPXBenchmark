"""Hypothetical single-bar exits and lot accounting, not a portfolio backtest."""

from dataclasses import replace
from datetime import date

from .risk import CostModel, Position, RiskProfile, ONE, decimal_value
from .screen import _validate_bar


def close_lot(position, *, quantity, session, reference_price, costs, reason, limit=False):
    """Allocate entry fees proportionally; never sell more than the remaining lot."""
    if not isinstance(position, Position) or not isinstance(costs, CostModel):
        raise ValueError("A position and cost model are required")
    if type(quantity) is not int or not 1 <= quantity <= position.quantity:
        raise ValueError("Invalid closing quantity")
    if (type(session) is not date or session < position.entry_session
            or (position.as_of is not None and session <= position.as_of)):
        raise ValueError("A close must follow the recorded position state")
    if not isinstance(reason, str) or not reason.strip() or type(limit) is not bool:
        raise ValueError("Declare the closing reason and order model")
    price = decimal_value(reference_price, positive=True)
    fill = price if limit else costs.market_fill(price, "sell")
    notional = quantity * fill
    exit_fee = costs.fee(notional)
    entry_fee_allocated = position.entry_fee * quantity / position.quantity
    gross = quantity * (fill - position.entry_price)
    remaining = (replace(position, quantity=position.quantity - quantity,
                         entry_fee=position.entry_fee - entry_fee_allocated)
                 if quantity < position.quantity else None)
    return {"decision": "MODELED_EXIT", "reason": reason, "session": session,
            "quantity": quantity, "fill_price": fill, "exit_fee": exit_fee,
            "entry_fee_allocated": entry_fee_allocated, "cash_credit": notional - exit_fee,
            "gross_pnl": gross, "net_pnl": gross - entry_fee_allocated - exit_fee,
            "remaining_position": remaining, "execution_assumed": True,
            "financial_orders_sent": False}


def observe_exit_bar(position, bar, *, sessions, profile, costs, trend_failed):
    """Apply old levels first. Close-derived stops or exits act next session only."""
    if not isinstance(position, Position) or not isinstance(profile, RiskProfile) or not isinstance(costs, CostModel) or type(trend_failed) is not bool:
        raise ValueError("Declare position, profile, costs and a known close-time trend decision")
    _validate_bar(bar)
    days = list(sessions)
    if (any(type(d) is not date for d in days) or days != sorted(set(days)) or bar.session not in days):
        raise ValueError("An ordered explicit session calendar is required")
    if position.as_of is None:
        if bar.session != position.entry_session or position.entry_price != costs.market_fill(bar.open, "buy"):
            raise ValueError("An unprocessed entry must be the explicitly modeled opening fill")
        if position.entry_fee != costs.fee(position.quantity * position.entry_price):
            raise ValueError("Entry fee does not match the declared fill model")
    else:
        if position.as_of not in days or days.index(position.as_of) + 1 != days.index(bar.session):
            raise ValueError("Do not skip or repeat an unresolved position session")
    result = {"status": "PASS", "decision": "HOLD", "session": bar.session,
              "active_stop": position.stop, "new_position": position,
              "cash_credit": None, "financial_orders_sent": False,
              "strategy_evaluation_performed": False}
    if bar.volume == 0:
        result.update(status="INCOMPLETE", decision="UNRESOLVED_ZERO_VOLUME")
        return result

    def sell(price, reason, *, limit=False):
        trade = close_lot(position, quantity=position.quantity, session=bar.session,
                          reference_price=price, costs=costs, reason=reason, limit=limit)
        return dict(result, decision="EXIT", new_position=None, cash_credit=trade["cash_credit"], trade=trade)

    opening, low, high, close = (decimal_value(getattr(bar, key), positive=True) for key in ("open", "low", "high", "close"))
    if position.pending_exit is not None:
        return sell(opening, "prior_close:" + position.pending_exit)
    if opening <= position.stop:
        return sell(opening, "gap_or_open_at_stop")
    if position.target is not None and opening >= position.target:
        # Deliberately do not assume favorable opening price improvement on a limit.
        return sell(position.target, "opening_at_or_above_target", limit=True)
    stop_hit = low <= position.stop
    target_hit = position.target is not None and high >= position.target
    if stop_hit and target_hit:
        return dict(result, status="INCOMPLETE", decision="AMBIGUOUS_STOP_AND_TARGET",
                    issue="Daily OHLC does not reveal which level traded first")
    if stop_hit:
        return sell(position.stop, "active_stop")
    if target_hit:
        return sell(position.target, "profit_target", limit=True)

    next_stop = position.stop
    pending = "trend_invalidation" if trend_failed else None
    if profile.trailing_fraction is not None:
        proposed = max(position.stop, high * (ONE - profile.trailing_fraction))
        if proposed >= close:
            pending = pending or "trailing_level_breached_at_close"
        else:
            next_stop = proposed
    updated = replace(position, mark=close, as_of=bar.session, stop=next_stop, pending_exit=pending)
    return dict(result, new_position=updated, next_stop=next_stop,
                pending_exit=pending, stop_update_effective="next_session_only")
