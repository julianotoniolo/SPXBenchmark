"""Causal, explainable technical screening; no portfolio simulation or orders."""

from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from datetime import date
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from statistics import fmean


@dataclass(frozen=True)
class Bar:
    session: date
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class TrendProfile:
    """Explicit research configuration, deliberately separate from old baselines."""

    profile_id: str
    ma_short: int
    ma_middle: int
    ma_long: int
    ma_rise_lag: int
    year_sessions: int
    min_above_low: float
    max_below_high: float
    rs_lookback: int
    rs_min_percentile: float

    def __post_init__(self):
        if not isinstance(self.profile_id, str) or not self.profile_id.strip():
            raise ValueError("A nonempty profile_id is required")
        for key in ("ma_short", "ma_middle", "ma_long", "ma_rise_lag", "year_sessions", "rs_lookback"):
            if type(getattr(self, key)) is not int or getattr(self, key) < 1:
                raise ValueError(f"{key} must be a positive integer")
        if not self.ma_short < self.ma_middle < self.ma_long:
            raise ValueError("Moving-average periods must be strictly increasing")
        for key in ("min_above_low", "max_below_high", "rs_min_percentile"):
            value = getattr(self, key)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{key} must be finite")
        if self.min_above_low < 0 or not 0 <= self.max_below_high < 1:
            raise ValueError("Invalid low/high distance thresholds")
        if not 0 <= self.rs_min_percentile <= 100:
            raise ValueError("RS percentile must be in [0, 100]")

    @property
    def required_sessions(self):
        return max(self.ma_long + self.ma_rise_lag, self.year_sessions, self.rs_lookback + 1)


def _iso(value):
    if not isinstance(value, str):
        raise ValueError("Dates must use YYYY-MM-DD")
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("Dates must use YYYY-MM-DD")
    return result


def _finite(value, *, positive=False):
    if isinstance(value, bool):
        raise ValueError("Boolean is not a price or volume")
    result = float(value)
    if not math.isfinite(result) or (result <= 0 if positive else result < 0):
        raise ValueError("Prices must be positive and volume nonnegative, all finite")
    return result


def _validate_bar(bar):
    if not isinstance(bar, Bar) or type(bar.session) is not date:
        raise ValueError("Expected dated Bar records")
    if any(type(getattr(bar, key)) not in (int, float) for key in ("open", "high", "low", "close", "volume")):
        raise ValueError("Bar values must be numeric, not strings or booleans")
    op, hi, lo, cl = (_finite(getattr(bar, key), positive=True)
                      for key in ("open", "high", "low", "close"))
    _finite(bar.volume)
    if not lo <= min(op, cl) <= max(op, cl) <= hi:
        raise ValueError("Invalid OHLC range")


def percentile_ranks(returns):
    """Midpoint empirical percentiles: 100 * (less + 0.5 * equal) / N."""
    if len(returns) < 2:
        raise ValueError("RS requires at least two reference-universe members")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in returns.values()):
        raise ValueError("Returns must be finite numbers")
    values = sorted(returns.values())
    count = len(values)
    return {symbol: 100 * (bisect_left(values, value)
                           + 0.5 * (bisect_right(values, value) - bisect_left(values, value))) / count
            for symbol, value in returns.items()}


def _members(universe, as_of):
    if not isinstance(universe, dict) or type(universe.get("schema_version")) is not int or universe["schema_version"] != 1:
        raise ValueError("Universe requires schema_version 1")
    if _iso(universe.get("as_of")) != as_of:
        raise ValueError("Universe must describe the exact screening date")
    if _iso(universe.get("available_as_of")) > as_of:
        raise ValueError("Future universe membership is not available at the screening date")
    if universe.get("data_kind") not in ("synthetic", "market"):
        raise ValueError("Declare synthetic or market data_kind")
    if not isinstance(universe.get("source"), str) or not universe["source"].strip():
        raise ValueError("Universe requires a source declaration")
    if universe.get("price_basis") not in ("raw", "split_adjusted", "total_return_proxy") or universe.get("prices_same_basis") is not True:
        raise ValueError("Declare a consistent OHLC adjustment basis")
    members = universe.get("members")
    if not isinstance(members, list) or not members:
        raise ValueError("An explicit nonempty reference universe is required")
    result = {}
    identities = set()
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("Each member must declare symbol and security_id")
        symbol, identity = member.get("symbol"), member.get("security_id")
        if any(not isinstance(v, str) or not v.strip() for v in (symbol, identity)):
            raise ValueError("Each member must declare symbol and security_id")
        if symbol in result or identity in identities:
            raise ValueError("Duplicate symbols or security identities in reference universe")
        result[symbol] = identity
        identities.add(identity)
    return result


def _history(bars, sessions, as_of):
    """Future observations never enter a feature or the validation of its prefix."""
    by_date = {}
    previous = None
    for bar in bars:
        if not isinstance(bar, Bar) or type(bar.session) is not date:
            raise ValueError("Expected dated Bar records")
        if bar.session > as_of:
            continue
        _validate_bar(bar)
        if previous is not None and bar.session <= previous:
            raise ValueError("Duplicate or unordered historical price sessions")
        if bar.session not in sessions:
            raise ValueError("Price date is absent from the reference calendar")
        previous = bar.session
        by_date[bar.session] = bar
    return by_date


def _features(by_date, sessions, profile):
    def window(size, lag=0):
        if len(sessions) < size + lag:
            return None
        dates = sessions[len(sessions) - size - lag:len(sessions) - lag]
        return [by_date[d] for d in dates] if all(d in by_date for d in dates) else None

    def sma(size, lag=0):
        bars = window(size, lag)
        return fmean(b.close for b in bars) if bars is not None else None

    current = by_date.get(sessions[-1])
    year = window(profile.year_sessions)
    rs = window(profile.rs_lookback + 1)
    change = rs[-1].close / rs[0].close - 1 if rs else None
    if change is not None and not math.isfinite(change):
        raise ValueError("Relative-strength return overflow")
    return {"close": current.close if current else None,
            "sma_short": sma(profile.ma_short), "sma_middle": sma(profile.ma_middle),
            "sma_long": sma(profile.ma_long),
            "sma_long_lagged": sma(profile.ma_long, profile.ma_rise_lag),
            "year_low": min(b.low for b in year) if year else None,
            "year_high": max(b.high for b in year) if year else None,
            "rs_period_return": change}


def screen_universe(histories, *, sessions, as_of, universe, profile):
    """Evaluate eight research criteria at the close, retaining every universe member."""
    if type(as_of) is not date or not isinstance(profile, TrendProfile):
        raise ValueError("An as_of date and explicit TrendProfile are required")
    members = _members(universe, as_of)
    sessions = list(sessions)
    if any(type(day) is not date for day in sessions):
        raise ValueError("Calendar must contain dates")
    days = [day for day in sessions if day <= as_of]
    if not days or days != sorted(set(days)) or days[-1] != as_of:
        raise ValueError("Calendar must be unique, ordered and end on the screening session")
    day_set = set(days)
    features, missing = {}, {}
    for symbol in sorted(members):
        by_date = _history(histories.get(symbol, ()), day_set, as_of)
        features[symbol] = _features(by_date, days, profile)
        expected = days[-profile.required_sessions:]
        missing[symbol] = [d.isoformat() for d in expected if d not in by_date]
    returns = {symbol: f["rs_period_return"] for symbol, f in features.items()}
    rs_ready = len(returns) >= 2 and all(value is not None for value in returns.values())
    ranks = percentile_ranks(returns) if rs_ready else {}
    results = []
    for symbol, f in features.items():
        criteria = []

        def check(code, keys, predicate, expression):
            value = predicate() if all(f[key] is not None for key in keys) else None
            criteria.append({"code": code, "passed": value, "expression": expression})

        check("price_above_middle_and_long", ("close", "sma_middle", "sma_long"),
              lambda: f["close"] > f["sma_middle"] and f["close"] > f["sma_long"], "close > SMA_middle and close > SMA_long")
        check("middle_above_long", ("sma_middle", "sma_long"),
              lambda: f["sma_middle"] > f["sma_long"], "SMA_middle > SMA_long")
        check("long_average_rising", ("sma_long", "sma_long_lagged"),
              lambda: f["sma_long"] > f["sma_long_lagged"], "SMA_long[t] > SMA_long[t - rise_lag]")
        check("short_above_middle_and_long", ("sma_short", "sma_middle", "sma_long"),
              lambda: f["sma_short"] > f["sma_middle"] and f["sma_short"] > f["sma_long"], "SMA_short > SMA_middle and SMA_short > SMA_long")
        check("price_above_short", ("close", "sma_short"),
              lambda: f["close"] > f["sma_short"], "close > SMA_short")
        check("distance_above_year_low", ("close", "year_low"),
              lambda: f["close"] >= (1 + profile.min_above_low) * f["year_low"], "close >= (1 + min_above_low) * year_low")
        check("distance_below_year_high", ("close", "year_high"),
              lambda: f["close"] >= (1 - profile.max_below_high) * f["year_high"], "close >= (1 - max_below_high) * year_high")
        f["rs_proxy_percentile"] = ranks.get(symbol)
        check("rs_proxy_percentile", ("rs_proxy_percentile",),
              lambda: f["rs_proxy_percentile"] >= profile.rs_min_percentile, "RS_return_percentile >= rs_min_percentile")
        known = all(c["passed"] is not None for c in criteria)
        match = all(c["passed"] for c in criteria) if known else None
        results.append({"symbol": symbol, "security_id": members[symbol],
                        "decision": "INCOMPLETE" if not known else ("TECHNICAL_MATCH" if match else "REJECTED"),
                        "technical_match": match, "features": f, "criteria": criteria,
                        "failed_criteria": [c["code"] for c in criteria if c["passed"] is False],
                        "unknown_criteria": [c["code"] for c in criteria if c["passed"] is None],
                        "missing_required_sessions": missing[symbol]})
    return {"schema_version": 1, "report_kind": "trend_template_research_screen",
            "status": "PASS" if all(r["decision"] != "INCOMPLETE" for r in results) else "INCOMPLETE",
            "as_of": as_of.isoformat(), "evaluation_time": "after_session_close",
            "profile": asdict(profile), "methodology_status": "draft_not_approved_for_backtesting",
            "universe": {"members": len(members), "source": universe["source"],
                         "data_kind": universe["data_kind"], "price_basis": universe["price_basis"],
                         "currency": universe.get("currency")},
            "relative_strength": {"method": "single_period_return_midpoint_percentile",
                                  "is_ibd_rating": False, "reference_members": len(members),
                                  "ranked_members": len(ranks), "complete_reference_universe": rs_ready,
                                  "unavailable_returns": [s for s, value in returns.items() if value is None]},
            "technical_matches": [r["symbol"] for r in results if r["technical_match"] is True],
            "results": results, "buy_signals_generated": False, "strategy_evaluation_performed": False,
            "limitations": ["Universe provenance, security identities and adjustments require independent review",
                            "RS is a disclosed return percentile, not the proprietary IBD Rating",
                            "Endpoint MA rise and session-based year are explicit research conventions",
                            "Fundamentals, market regime, VCP, entry, exits and portfolio risk are not evaluated",
                            "A technical match is a screening result; no order or backtest is performed"]}


def load_screen_inputs(prices_path, *, calendar_path, universe_path, profile_path, as_of):
    """Load the identified panel without changing its data or investment rules."""
    paths = {"prices": Path(prices_path), "calendar": Path(calendar_path),
             "universe": Path(universe_path), "profile": Path(profile_path)}
    raw = {key: path.read_bytes() for key, path in paths.items()}
    universe = json.loads(raw["universe"])
    members = _members(universe, as_of)
    config = json.loads(raw["profile"])
    if not isinstance(config, dict) or config.get("methodology_status") != "draft":
        raise ValueError("This implementation accepts explicit draft research profiles only")
    if type(config.get("schema_version")) is not int or config["schema_version"] != 1:
        raise ValueError("Profile requires schema_version 1")
    parameters = config.get("parameters")
    if not isinstance(parameters, dict) or set(parameters) != set(TrendProfile.__dataclass_fields__):
        raise ValueError("Profile must declare exactly the TrendProfile parameters")
    profile = TrendProfile(**parameters)

    def table(key, columns):
        reader = csv.DictReader(io.StringIO(raw[key].decode("utf-8-sig"), newline=""), strict=True)
        fields = reader.fieldnames or []
        if not columns <= set(fields) or len(fields) != len(set(fields)):
            raise ValueError(f"Invalid {key} CSV header")
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Invalid {key} CSV row width")
            yield row

    sessions = [_iso(row["date"]) for row in table("calendar", {"date"})]
    histories = {symbol: [] for symbol in members}
    for row in table("prices", {"date", "symbol", "security_id", "open", "high", "low", "close", "volume"}):
        day = _iso(row["date"])
        symbol = row["symbol"]
        if day > as_of or symbol not in members:
            continue
        if row["security_id"] != members[symbol]:
            raise ValueError(f"Mixed security identity for {symbol}; do not graft reused ticker histories")
        values = [_finite(row[key], positive=key != "volume") for key in ("open", "high", "low", "close", "volume")]
        histories[symbol].append(Bar(day, *values))
    inputs = {key: {"filename": paths[key].name, "sha256": hashlib.sha256(value).hexdigest()}
              for key, value in raw.items()}
    return histories, sessions, universe, profile, inputs


def screen_files(prices_path, *, calendar_path, universe_path, profile_path, as_of):
    """Load immutable, identified panel data and include all four input fingerprints."""
    histories, sessions, universe, profile, inputs = load_screen_inputs(
        prices_path, calendar_path=calendar_path, universe_path=universe_path,
        profile_path=profile_path, as_of=as_of)
    report = screen_universe(histories, sessions=sessions, as_of=as_of, universe=universe, profile=profile)
    report["inputs"] = inputs
    return report
