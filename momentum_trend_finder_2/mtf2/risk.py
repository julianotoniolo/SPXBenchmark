"""Decimal risk arithmetic and draft reservations; never broker instructions."""

from dataclasses import asdict, dataclass, is_dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_FLOOR


ZERO = Decimal("0")
ONE = Decimal("1")
BPS = Decimal("10000")


def decimal_value(value, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("Expected an explicit decimal number")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal number") from exc
    if not result.is_finite() or (result <= 0 if positive else result < 0):
        raise ValueError("Expected a finite positive price or nonnegative amount")
    return result


def json_default(value):
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Nonfinite amount")
        return str(value)
    if type(value) is date:
        return value.isoformat()
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _identity(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("A nonempty security, issuer or symbol identity is required")


@dataclass(frozen=True)
class CostModel:
    commission_bps: Decimal
    slippage_bps: Decimal
    fixed_fee: Decimal

    def __post_init__(self):
        for name in ("commission_bps", "slippage_bps", "fixed_fee"):
            object.__setattr__(self, name, decimal_value(getattr(self, name)))
        if self.commission_bps >= BPS or self.slippage_bps >= BPS:
            raise ValueError("Cost rates must be below 10000 basis points")

    def fee(self, notional):
        return decimal_value(notional) * self.commission_bps / BPS + self.fixed_fee

    def market_fill(self, price, side):
        if side not in ("buy", "sell"):
            raise ValueError("Declare buy or sell")
        price = decimal_value(price, positive=True)
        return price * (ONE + self.slippage_bps / BPS if side == "buy" else ONE - self.slippage_bps / BPS)


@dataclass(frozen=True)
class RiskProfile:
    profile_id: str
    risk_fraction: Decimal
    max_position_fraction: Decimal
    max_gross_fraction: Decimal
    max_open_risk_fraction: Decimal
    max_positions: int
    max_stop_fraction: Decimal
    trailing_fraction: Decimal | None
    target_r_multiple: Decimal | None

    def __post_init__(self):
        _identity(self.profile_id)
        for name in ("risk_fraction", "max_position_fraction", "max_gross_fraction", "max_open_risk_fraction", "max_stop_fraction"):
            value = decimal_value(getattr(self, name), positive=True)
            if value > ONE:
                raise ValueError(f"{name} must be in (0, 1]")
            object.__setattr__(self, name, value)
        if self.max_position_fraction > self.max_gross_fraction or self.risk_fraction > self.max_open_risk_fraction:
            raise ValueError("Per-position limits cannot exceed portfolio limits")
        if type(self.max_positions) is not int or self.max_positions < 1:
            raise ValueError("max_positions must be a positive integer")
        if self.trailing_fraction is not None:
            value = decimal_value(self.trailing_fraction, positive=True)
            if value >= ONE:
                raise ValueError("Trailing fraction must be below one")
            object.__setattr__(self, "trailing_fraction", value)
        if self.target_r_multiple is not None:
            object.__setattr__(self, "target_r_multiple", decimal_value(self.target_r_multiple, positive=True))


@dataclass(frozen=True)
class Position:
    symbol: str
    security_id: str
    issuer_id: str
    quantity: int
    entry_session: date
    entry_price: Decimal
    entry_fee: Decimal
    stop: Decimal
    mark: Decimal
    as_of: date | None
    target: Decimal | None
    pending_exit: str | None

    def __post_init__(self):
        for value in (self.symbol, self.security_id, self.issuer_id):
            _identity(value)
        if type(self.quantity) is not int or self.quantity < 1:
            raise ValueError("Only positive integer long quantities are supported")
        if type(self.entry_session) is not date or (self.as_of is not None and
                (type(self.as_of) is not date or self.as_of < self.entry_session)):
            raise ValueError("Invalid position dates")
        for name in ("entry_price", "entry_fee", "stop", "mark"):
            object.__setattr__(self, name, decimal_value(getattr(self, name), positive=name != "entry_fee"))
        if self.target is not None:
            value = decimal_value(self.target, positive=True)
            if value <= max(self.entry_price, self.stop):
                raise ValueError("Long target must be above entry and active stop")
            object.__setattr__(self, "target", value)
        if self.pending_exit is not None:
            _identity(self.pending_exit)
            if self.as_of is None:
                raise ValueError("A pending close decision needs an observed session")


@dataclass(frozen=True)
class Portfolio:
    as_of: date
    cash: Decimal
    positions: tuple

    def __post_init__(self):
        if type(self.as_of) is not date:
            raise ValueError("Portfolio requires an explicit close date")
        object.__setattr__(self, "cash", decimal_value(self.cash))
        object.__setattr__(self, "positions", tuple(self.positions))
        seen = set()
        for position in self.positions:
            if not isinstance(position, Position) or position.as_of != self.as_of:
                raise ValueError("All position marks must describe the portfolio close date")
            if position.security_id in seen:
                raise ValueError("Duplicate position security identity")
            seen.add(position.security_id)
        if self.equity <= 0:
            raise ValueError("Portfolio equity must be positive")

    @property
    def gross(self):
        return sum((p.quantity * p.mark for p in self.positions), ZERO)

    @property
    def equity(self):
        return self.cash + self.gross

    def open_risk(self, costs):
        return sum((max(ZERO, p.quantity * p.mark -
                        (p.quantity * costs.market_fill(p.stop, "sell") -
                         costs.fee(p.quantity * costs.market_fill(p.stop, "sell"))))
                    for p in self.positions), ZERO)


@dataclass(frozen=True)
class EntrySetup:
    symbol: str
    security_id: str
    issuer_id: str
    signal_session: date
    pivot: Decimal
    structural_low: Decimal
    max_extension: Decimal

    def __post_init__(self):
        for value in (self.symbol, self.security_id, self.issuer_id):
            _identity(value)
        if type(self.signal_session) is not date:
            raise ValueError("Signal date is required")
        for name in ("pivot", "structural_low", "max_extension"):
            object.__setattr__(self, name, decimal_value(getattr(self, name), positive=True))
        if self.structural_low >= self.pivot or self.max_extension >= ONE:
            raise ValueError("Invalid structural stop or extension limit")


@dataclass(frozen=True)
class Reservations:
    cash: Decimal = ZERO
    notional: Decimal = ZERO
    risk: Decimal = ZERO
    securities: tuple = ()
    issuers: tuple = ()

    def __post_init__(self):
        for name in ("cash", "notional", "risk"):
            object.__setattr__(self, name, decimal_value(getattr(self, name)))
        for name in ("securities", "issuers"):
            values = tuple(getattr(self, name))
            for value in values:
                _identity(value)
            if len(values) != len(set(values)):
                raise ValueError("Duplicate draft reservation identity")
            object.__setattr__(self, name, values)
        if len(self.securities) != len(self.issuers):
            raise ValueError("Each reservation needs one security and issuer")

    def reserve(self, plan):
        if plan["decision"] != "DRAFT_PLAN":
            return self
        return Reservations(self.cash + plan["cash_required"], self.notional + plan["notional"],
                            self.risk + plan["planned_stop_loss"],
                            self.securities + (plan["security_id"],), self.issuers + (plan["issuer_id"],))


def _floor_capacity(amount, unit):
    return max(0, int((amount / unit).to_integral_value(rounding=ROUND_FLOOR)))


def plan_entry(setup, portfolio, *, opening_session, opening_price, profile, costs, reservations=None):
    """Reserve a hypothetical next-open entry using frozen prior-close budgets."""
    if not isinstance(setup, EntrySetup) or not isinstance(portfolio, Portfolio) or not isinstance(profile, RiskProfile) or not isinstance(costs, CostModel):
        raise ValueError("Typed setup, portfolio, risk profile and costs are required")
    if portfolio.as_of != setup.signal_session or type(opening_session) is not date or opening_session <= setup.signal_session:
        raise ValueError("Entry must follow the signal and frozen portfolio close")
    reservations = Reservations() if reservations is None else reservations
    if not isinstance(reservations, Reservations):
        raise ValueError("Invalid draft reservations")
    raw_open = decimal_value(opening_price, positive=True)
    fill = costs.market_fill(raw_open, "buy")
    stop = setup.structural_low
    stop_fill = costs.market_fill(stop, "sell")
    equity = portfolio.equity
    record = {"symbol": setup.symbol, "security_id": setup.security_id, "issuer_id": setup.issuer_id,
              "decision": "REJECTED", "quantity": 0, "reasons": [],
              "signal_session": setup.signal_session, "opening_session": opening_session,
              "reference_equity": equity, "reference_equity_as_of": portfolio.as_of,
              "opening_price": raw_open, "modeled_entry_price": fill, "initial_stop": stop,
              "modeled_stop_fill": stop_fill, "executable": False}
    reasons = record["reasons"]
    if raw_open <= setup.pivot:
        reasons.append("opening_not_above_pivot")
    if fill > setup.pivot * (ONE + setup.max_extension):
        reasons.append("opening_extension_exceeded")
    if fill <= stop or (fill - stop) / fill > profile.max_stop_fraction:
        reasons.append("structural_stop_distance_exceeded")
    if setup.security_id in {p.security_id for p in portfolio.positions} | set(reservations.securities):
        reasons.append("existing_security_no_additions")
    if setup.issuer_id in {p.issuer_id for p in portfolio.positions} | set(reservations.issuers):
        reasons.append("existing_issuer_no_additions")
    if len(portfolio.positions) + len(reservations.securities) >= profile.max_positions:
        reasons.append("position_count_limit")
    if any(p.pending_exit is not None or p.mark <= p.stop for p in portfolio.positions):
        reasons.append("unresolved_position_exit")
    if reasons:
        return record

    entry_unit = fill * (ONE + costs.commission_bps / BPS)
    stop_unit = stop_fill * (ONE - costs.commission_bps / BPS)
    risk_unit = entry_unit - stop_unit
    fixed_roundtrip = 2 * costs.fixed_fee
    trade_budget = equity * profile.risk_fraction
    remaining_risk = equity * profile.max_open_risk_fraction - portfolio.open_risk(costs) - reservations.risk
    remaining_cash = portfolio.cash - reservations.cash
    remaining_gross = equity * profile.max_gross_fraction - portfolio.gross - reservations.notional
    caps = {"trade_risk": _floor_capacity(trade_budget - fixed_roundtrip, risk_unit),
            "portfolio_risk": _floor_capacity(remaining_risk - fixed_roundtrip, risk_unit),
            "cash": _floor_capacity(remaining_cash - costs.fixed_fee, entry_unit),
            "position_weight": _floor_capacity(equity * profile.max_position_fraction, fill),
            "gross_exposure": _floor_capacity(remaining_gross, fill)}
    quantity = min(caps.values())

    def amounts(q):
        notional = q * fill
        entry_fee = costs.fee(notional)
        cash = notional + entry_fee
        stop_notional = q * stop_fill
        risk = cash - (stop_notional - costs.fee(stop_notional))
        return notional, entry_fee, cash, risk

    # Decimal division can land exactly on a boundary. Recheck actual totals.
    while quantity:
        notional, entry_fee, cash, risk = amounts(quantity)
        if (cash <= remaining_cash and risk <= min(trade_budget, remaining_risk)
                and notional <= min(remaining_gross, equity * profile.max_position_fraction)):
            break
        quantity -= 1
    record.update(quantity_caps=caps, risk_budget=trade_budget, remaining_portfolio_risk=remaining_risk)
    if quantity < 1:
        reasons.append("insufficient_capacity_for_one_share")
        return record
    notional, entry_fee, cash, risk = amounts(quantity)
    record.update(decision="DRAFT_PLAN", quantity=quantity, notional=notional,
                  modeled_entry_fee=entry_fee, cash_required=cash, planned_stop_loss=risk,
                  planned_loss_is_guaranteed=False,
                  target_price=fill + (fill - stop) * profile.target_r_multiple if profile.target_r_multiple is not None else None,
                  binding_limits=[name for name, cap in caps.items() if cap == quantity])
    return record
