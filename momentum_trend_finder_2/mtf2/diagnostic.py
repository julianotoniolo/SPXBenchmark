"""Hash-gated, event-free diagnostic adapter and explicit benchmark accounting.

The freeze is a reproducibility receipt, not a certification of economic data.
No downloads, optimization, broker connections or original-baseline replacement.
"""

from dataclasses import asdict
from datetime import date
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import statistics

from .engine import EngineProfile, _simulate_portfolio
from .plans import _day, _table
from .risk import CostModel, Portfolio, RiskProfile, ZERO, decimal_value
from .screen import Bar, TrendProfile, _history, _finite
from .vcp import VcpProfile


def digest(value):
    return hashlib.sha256(value).hexdigest()


def performance_metrics(equities):
    """Seed plus daily closing equity; 252 sessions, zero RF/target, sample Sharpe."""
    values = [float(decimal_value(v, positive=True)) for v in equities]
    if len(values) < 3:
        raise ValueError("At least seed and two evaluation sessions are required")
    returns = [b/a-1 for a, b in zip(values, values[1:])]
    mean = statistics.mean(returns)
    stdev = statistics.stdev(returns)
    downside = math.sqrt(statistics.mean(min(r, 0.0)**2 for r in returns))
    peak = values[0]
    drawdown = 0.0
    for value in values:
        peak = max(peak, value)
        drawdown = min(drawdown, value/peak-1)
    return {"evaluation_sessions": len(returns), "total_return": values[-1]/values[0]-1,
            "cagr": (values[-1]/values[0])**(252/len(returns))-1,
            "sharpe": math.sqrt(252)*mean/stdev if stdev else None,
            "sortino": math.sqrt(252)*mean/downside if downside else None,
            "maximum_drawdown": drawdown, "final_equity": values[-1],
            "annual_sessions": 252, "risk_free_annual": 0, "sortino_target_daily": 0,
            "sharpe_ddof": 1}


def benchmark_ledger(bars, *, sessions, seed, start, end, initial_cash, costs, dividends):
    """First-open integer buy; distributions receivable at ex-date, never reinvested.

    Receivables stay separate from settled cash. No assumed payment dates,
    reinvestment, final liquidation, tax, cash interest or FX are introduced.
    """
    days = [d for d in sessions if start <= d <= end]
    if not days or days[0] != start or days[-1] != end:
        raise ValueError("Benchmark scope must match reference sessions")
    by_date = _history(tuple(bars), set(sessions), end)
    if any(d not in by_date for d in days):
        raise ValueError("Incomplete benchmark daily panel")
    cash = decimal_value(initial_cash, positive=True)
    fill = costs.market_fill(by_date[start].open, side="buy")
    # Solve q*fill*(1+proportional fee)+fixed <= initial cash.
    quantity = int((cash-costs.fixed_fee)/(fill*(Decimal(1)+costs.commission_bps/Decimal(10000))))
    if quantity < 1:
        raise ValueError("Benchmark initial capital cannot fund one share")
    fee = costs.fee(fill*quantity)
    residual = cash - fill*quantity - fee
    receivable = ZERO
    records = [{"session": seed, "seed": True, "cash": cash,
                "dividends_receivable": ZERO, "gross": ZERO, "equity": cash}]
    for day in days:
        # Shares purchased on an ex-date have no entitlement to that distribution.
        accrued = decimal_value(dividends.get(day, ZERO))*quantity if day > start else ZERO
        receivable += accrued
        gross = decimal_value(by_date[day].close, positive=True)*quantity
        records.append({"session": day, "seed": False, "cash": residual,
                        "dividends_receivable": receivable, "dividend_accrual": accrued,
                        "gross": gross, "equity": residual+receivable+gross})
    return {"convention": "integer buy at first open; ex-date receivable; no dividend reinvestment",
            "quantity": quantity, "entry_fill": fill, "entry_fee": fee,
            "entry_slippage_cost": (fill-decimal_value(by_date[start].open, positive=True))*quantity,
            "daily_states": records, "metrics": performance_metrics(r["equity"] for r in records)}


def _checked_file(root, name, expected):
    if not isinstance(name, str) or not isinstance(expected, str) or len(expected) != 64:
        raise ValueError("Every frozen file requires a SHA-256")
    path = (root/name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Frozen input escapes its declared bundle")
    raw = path.read_bytes()
    if digest(raw) != expected:
        raise ValueError(f"Frozen input hash mismatch: {name}")
    return raw


def verify_freeze(manifest_path, *, expected_sha256):
    """Verify externally supplied execution hash, scope, inputs and running package."""
    manifest_path = Path(manifest_path)
    raw = manifest_path.read_bytes()
    if digest(raw) != expected_sha256:
        raise ValueError("Execution freeze hash mismatch")
    lock = json.loads(raw)
    if lock.get("schema_version") != 1 or lock.get("scope_file") != "scope_freeze.json":
        raise ValueError("Explicit execution and scope freezes are required")
    if lock.get("entry_uncertainty_policy") != "no_entry_and_log":
        raise ValueError("Freeze the conservative unresolved-setup policy before execution")
    root = manifest_path.parent.resolve()
    scope_raw = _checked_file(root, lock["scope_file"], lock["scope_sha256"])
    scope = json.loads(scope_raw)
    if (scope.get("schema_version") != 1 or scope.get("data_kind") != "market"
            or scope.get("optimization_performed") is not False or scope.get("out_of_sample") is not False):
        raise ValueError("Only an explicitly limited, non-optimized historical diagnostic is allowed")
    inputs = {name: _checked_file(root, name, sha) for name, sha in scope["files_sha256"].items()}
    required = {"prices.csv", "benchmarks.csv", "sessions.csv", "fixture.json", "events.json",
                "audit.json", "provenance.json", "minervini_2013_research_draft.json",
                "vcp_geometry_research_draft.json", "risk_execution_research_draft.json",
                "engine_synthetic_research_draft.json"}
    if not required <= set(inputs):
        raise ValueError("Incomplete frozen input bundle")
    package = Path(__file__).parent
    actual = {p.name: digest(p.read_bytes()) for p in package.glob("*.py")}
    if actual != lock.get("package_sha256"):
        raise ValueError("Running code differs from the pre-execution package freeze")
    return scope, inputs, {"execution_sha256": digest(raw), "scope_sha256": digest(scope_raw),
                           "code_base_commit": lock.get("code_base_commit"), "package_sha256": actual,
                           "entry_uncertainty_policy": lock["entry_uncertainty_policy"]}


def run_frozen_diagnostic(manifest_path, *, expected_sha256):
    scope, raw, receipt = verify_freeze(manifest_path, expected_sha256=expected_sha256)
    audit = json.loads(raw["audit.json"])
    if (audit.get("status") != "PASS_LIMITED_DIAGNOSTIC"
            or audit.get("strategy_event_free") is not True
            or audit.get("calendar_independently_checked") is not True
            or audit.get("economic_certification") is not False):
        raise ValueError("Limited data verification must precede the diagnostic")
    start, end, seed = (_day(scope[k]) for k in ("start", "end", "seed"))
    sessions = [_day(r["date"]) for r in _table(raw["sessions.csv"], {"date"})]
    if (sessions != sorted(set(sessions)) or seed not in sessions or start not in sessions
            or end != sessions[-1] or sessions[sessions.index(start)-1] != seed
            or str(sessions[0]) != scope["warmup_start"]):
        raise ValueError("Frozen calendar/scope mismatch")
    symbols, benchmarks = scope["symbols"], scope["benchmarks"]
    if (not isinstance(symbols, list) or not isinstance(benchmarks, list)
            or not symbols or benchmarks != ["SPY", "QQQ"]
            or symbols != sorted(set(symbols)) or set(symbols) & set(benchmarks)):
        raise ValueError("A fixed sorted cohort and SPY/QQQ controls are required")
    fixture = json.loads(raw["fixture.json"])
    if (fixture.get("data_kind") != "market" or fixture.get("price_basis") != "raw"
            or fixture.get("currency") != scope["currency"] or fixture.get("corporate_events") != []
            or set(fixture.get("securities", {})) != set(symbols)):
        raise ValueError("Observed raw-price, event-free fixed cohort required")
    registry = fixture["securities"]
    columns = {"date", "symbol", "security_id", "open", "high", "low", "close", "volume"}

    def panel(name, expected):
        histories = {s: [] for s in expected}
        for row in _table(raw[name], columns):
            s, day = row["symbol"], _day(row["date"])
            if s not in histories or day not in sessions:
                raise ValueError("Quote outside frozen cohort/calendar")
            if s in registry and row["security_id"] != registry[s]["security_id"]:
                raise ValueError("Quote identity differs from frozen registry")
            values = [_finite(row[k], positive=True) for k in ("open", "high", "low", "close", "volume")]
            histories[s].append(Bar(day, *values))
        for s, bars in histories.items():
            if [b.session for b in bars] != sessions:
                raise ValueError(f"Missing, duplicate or unordered frozen observations: {s}")
            _history(tuple(bars), set(sessions), end)
        return histories

    histories = panel("prices.csv", symbols)
    controls = panel("benchmarks.csv", benchmarks)
    dividends = {s: {} for s in benchmarks}
    for event in json.loads(raw["events.json"]):
        s, day = event["symbol"], _day(event["date"])
        if s in symbols or s not in dividends or event["kind"] != "dividends" or day not in sessions:
            raise ValueError("Unmodeled corporate event in frozen window")
        if day in dividends[s]:
            raise ValueError("Duplicate distribution event")
        dividends[s][day] = decimal_value(event["amount"], positive=True)
    universes = {}
    for universe in fixture["universes"]:
        day = _day(universe["as_of"])
        if day in universes:
            raise ValueError("Duplicate frozen universe date")
        if ([m["symbol"] for m in universe["members"]] != symbols
                or universe["allocation_priority"] != [registry[s]["security_id"] for s in symbols]
                or universe.get("currency") != scope["currency"]):
            raise ValueError("Frozen cohort/priority/currency changed")
        universes[day] = universe
    if sorted(universes) != [d for d in sessions if seed <= d <= end]:
        raise ValueError("Incomplete frozen universe calendar")
    initial = fixture["initial_portfolio"]
    if initial != {"as_of": str(seed), "cash": scope["initial_cash"], "positions": []}:
        raise ValueError("Diagnostic must start at its frozen empty-account seed")

    def profile(filename, cls):
        config = json.loads(raw[filename])
        if (config.get("schema_version") != 1 or config.get("methodology_status") != "draft"
                or set(config.get("parameters", {})) != set(cls.__dataclass_fields__)):
            raise ValueError("Complete frozen draft profile required")
        return cls(**config["parameters"]), config

    trend, _ = profile("minervini_2013_research_draft.json", TrendProfile)
    vcp, _ = profile("vcp_geometry_research_draft.json", VcpProfile)
    risk, config = profile("risk_execution_research_draft.json", RiskProfile)
    costs = CostModel(**config["costs"])
    engine, _ = profile("engine_synthetic_research_draft.json", EngineProfile)
    report = _simulate_portfolio(histories, sessions=sessions, universe_by_date=universes,
        securities=registry, initial_portfolio=Portfolio(seed, scope["initial_cash"], ()),
        start=start, end=end, trend_profile=trend, vcp_profile=vcp, risk_profile=risk,
        costs=costs, engine_profile=engine, data_kind="market",
        unresolved_setups=receipt["entry_uncertainty_policy"])
    report.update({"diagnostic_id": scope["diagnostic_id"], "freeze_receipt": receipt,
                   "scope": scope, "data_audit": audit, "original_baseline_reproduction": False,
                   "out_of_sample": False, "optimization_performed": False,
                   "benchmark_convention": scope["benchmark_convention"]})
    report["limitations"].extend(scope["limitations"])
    if report["status"] != "PASS":
        report["metrics"] = None
        report["benchmarks"] = None
        return report
    report["metrics"] = performance_metrics(row["equity"] for row in report["daily_states"])
    report["benchmarks"] = {s: benchmark_ledger(controls[s], sessions=sessions, seed=seed,
        start=start, end=end, initial_cash=scope["initial_cash"], costs=costs, dividends=dividends[s])
        for s in benchmarks}
    report["excess_return"] = {s: report["metrics"]["total_return"]-b["metrics"]["total_return"]
                               for s, b in report["benchmarks"].items()}
    report["diagnostics"] = {"entry_candidates": sum(r["entry_candidate"] is True
        for day in report["signals"] for r in day["screen"]["results"]),
        "modeled_entries": sum(e["kind"] == "MODELED_ENTRY" for e in report["events"]),
        "modeled_exits": sum(e["kind"] == "MODELED_EXIT" for e in report["events"]),
        "average_gross_exposure": statistics.mean(float(r["gross"]/r["equity"])
            for r in report["daily_states"][1:]), "profiles_unchanged": True}
    return report
