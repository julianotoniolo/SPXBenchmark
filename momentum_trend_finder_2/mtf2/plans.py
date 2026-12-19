"""Load identified research snapshots and reserve hypothetical entry budgets."""

from dataclasses import asdict
from datetime import date
import csv
import hashlib
import io
import json
from pathlib import Path

from .risk import CostModel, EntrySetup, Portfolio, Position, Reservations, RiskProfile, decimal_value, plan_entry


def _day(value):
    if not isinstance(value, str):
        raise ValueError("Dates must use YYYY-MM-DD")
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("Dates must use YYYY-MM-DD")
    return day


def _table(raw, required):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    fields = reader.fieldnames or []
    if set(fields) != required or len(fields) != len(set(fields)):
        raise ValueError("CSV must contain exactly the declared columns")
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError("Invalid CSV row width")
        yield row


def plan_entry_files(setups_path, *, portfolio_path, openings_path, calendar_path, risk_profile_path):
    """Plan only: no share purchase, account mutation or portfolio replay."""
    paths = {"setups": Path(setups_path), "portfolio": Path(portfolio_path),
             "openings": Path(openings_path), "calendar": Path(calendar_path),
             "risk_profile": Path(risk_profile_path)}
    raw = {key: value.read_bytes() for key, value in paths.items()}
    inputs = {key: {"filename": paths[key].name, "sha256": hashlib.sha256(value).hexdigest()}
              for key, value in raw.items()}
    source = json.loads(raw["setups"])
    snapshot = json.loads(raw["portfolio"])
    config = json.loads(raw["risk_profile"])
    for label, obj in (("setups", source), ("portfolio", snapshot), ("risk profile", config)):
        if not isinstance(obj, dict) or type(obj.get("schema_version")) is not int or obj["schema_version"] != 1:
            raise ValueError(f"Invalid {label} schema")
    if source.get("report_kind") != "experimental_trend_and_vcp_screen" or source.get("methodology_status") != "draft_not_approved_for_backtesting":
        raise ValueError("Use an identified draft M04/M05 screen")
    if config.get("methodology_status") != "draft":
        raise ValueError("Risk profile must remain an explicit draft")
    for key, cls in (("parameters", RiskProfile), ("costs", CostModel)):
        if not isinstance(config.get(key), dict) or set(config[key]) != set(cls.__dataclass_fields__):
            raise ValueError("Declare exactly the risk and cost model parameters")
    profile, costs = RiskProfile(**config["parameters"]), CostModel(**config["costs"])
    signal_day = _day(source.get("as_of"))
    if (_day(source["trend_screen"].get("as_of")) != signal_day
            or source["trend_screen"].get("report_kind") != "trend_template_research_screen"):
        raise ValueError("M04 and M05 must describe the same signal close")
    if _day(snapshot.get("as_of")) != signal_day or _day(snapshot.get("available_as_of")) > signal_day:
        raise ValueError("Portfolio and priority must be available at the signal close")
    universe = source["trend_screen"]["universe"]
    if snapshot.get("price_basis") != "raw" or universe.get("price_basis") != "raw":
        raise ValueError("Nominal cash planning requires raw prices and structural levels in that same basis")
    currency = snapshot.get("currency")
    if not isinstance(currency, str) or not currency.strip() or universe.get("currency") != currency:
        raise ValueError("Signal and portfolio currency must be explicitly identical; no FX conversion")
    if snapshot.get("data_kind") not in ("synthetic", "market") or universe.get("data_kind") != snapshot["data_kind"]:
        raise ValueError("Declare consistent synthetic or market inputs")
    if not isinstance(snapshot.get("source"), str) or not snapshot["source"].strip():
        raise ValueError("Declare the portfolio source")
    position_records = snapshot.get("positions")
    if not isinstance(position_records, list):
        raise ValueError("Declare all current positions")
    positions = []
    for record in position_records:
        if not isinstance(record, dict) or set(record) != set(Position.__dataclass_fields__):
            raise ValueError("Position record does not match the explicit state schema")
        item = dict(record, entry_session=_day(record["entry_session"]), as_of=_day(record["as_of"]))
        positions.append(Position(**item))
    portfolio = Portfolio(signal_day, snapshot.get("cash"), tuple(positions))

    days = [_day(row["date"]) for row in _table(raw["calendar"], {"date"})]
    if days != sorted(set(days)) or signal_day not in days:
        raise ValueError("Provide the ordered original reference calendar")
    index = days.index(signal_day)
    if index < 1 or index + 1 >= len(days):
        raise ValueError("Calendar needs the setup, signal and next execution session")
    if inputs["calendar"]["sha256"] != source["inputs"]["calendar"]["sha256"]:
        raise ValueError("Planning calendar differs from the frozen M04/M05 input")
    next_day = days[index + 1]
    rows = source.get("results")
    if not isinstance(rows, list):
        raise ValueError("Missing M04/M05 member decisions")
    candidates = {}
    declared_symbols = []
    trend_members = {}
    for row in source["trend_screen"]["results"]:
        if not isinstance(row, dict) or not isinstance(row.get("security_id"), str) or row["security_id"] in trend_members:
            raise ValueError("Invalid or duplicate M04 member identity")
        trend_members[row["security_id"]] = row
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid member decision")
        if row.get("entry_candidate") is True:
            pattern = row["vcp"]
            if (row.get("technical_match") is not True or pattern.get("entry_pattern_match") is not True
                    or pattern["setup"].get("matched") is not True or pattern["trigger"].get("matched") is not True
                    or _day(pattern["as_of"]) != signal_day or _day(pattern["setup_as_of"]) != days[index-1]):
                raise ValueError("Entry candidate does not carry matching causal M04/M05 evidence")
            identity = row["security_id"]
            technical = trend_members.get(identity)
            if not technical or technical.get("technical_match") is not True or technical.get("symbol") != row["symbol"]:
                raise ValueError("Candidate is inconsistent with the frozen M04 member decision")
            if identity in candidates or row["symbol"] in declared_symbols:
                raise ValueError("Duplicate candidate identity")
            candidates[identity] = row
            declared_symbols.append(row["symbol"])
    if sorted(declared_symbols) != sorted(source.get("entry_candidates", [])):
        raise ValueError("Candidate list differs from individual decisions")
    priority = snapshot.get("candidate_priority")
    if not isinstance(priority, list) or any(not isinstance(p, dict) or set(p) != {"security_id", "issuer_id"} for p in priority):
        raise ValueError("Declare priority and issuer identities at the signal close")
    if any(not isinstance(p[k], str) or not p[k].strip() for p in priority for k in ("security_id", "issuer_id")):
        raise ValueError("Priority requires nonempty security and issuer identities")
    identities = [p["security_id"] for p in priority]
    if len(identities) != len(set(identities)) or set(identities) != set(candidates):
        raise ValueError("Frozen priority must contain each candidate exactly once")
    openings = {}
    for row in _table(raw["openings"], {"date", "symbol", "security_id", "currency", "open"}):
        if _day(row["date"]) != next_day or row["currency"] != currency:
            raise ValueError("Opening quote must describe the next session and the same currency")
        identity = row["security_id"]
        if identity in openings:
            raise ValueError("Duplicate opening security identity")
        openings[identity] = dict(row, open=decimal_value(row["open"], positive=True))

    reservations = Reservations()
    plans = []
    incomplete = source.get("status") != "PASS" or source["trend_screen"].get("status") != "PASS"
    higher_priority_missing = incomplete
    for item in priority:
        row = candidates[item["security_id"]]
        opening = openings.get(item["security_id"])
        if higher_priority_missing or opening is None:
            reason = "prior_input_incomplete" if higher_priority_missing else "opening_missing"
            plans.append({"symbol": row["symbol"], "security_id": row["security_id"],
                          "decision": "INCOMPLETE", "quantity": 0, "reasons": [reason], "executable": False})
            incomplete = higher_priority_missing = True
            continue
        if opening["symbol"] != row["symbol"]:
            raise ValueError("Opening symbol does not match the security identity")
        setup = EntrySetup(row["symbol"], row["security_id"], item["issuer_id"], signal_day,
                           row["vcp"]["setup"]["pivot"], row["vcp"]["setup"]["final_low"],
                           row["vcp"]["profile"]["max_breakout_extension"])
        plan = plan_entry(setup, portfolio, opening_session=next_day, opening_price=opening["open"],
                          profile=profile, costs=costs, reservations=reservations)
        plans.append(plan)
        reservations = reservations.reserve(plan)
    return {"schema_version": 1, "report_kind": "draft_cash_and_risk_reservations",
            "status": "INCOMPLETE" if incomplete else "PASS", "methodology_status": "draft_not_approved_for_backtesting",
            "signal_as_of": signal_day, "opening_session": next_day, "currency": currency,
            "inputs": inputs, "source_screen_inputs": source["inputs"],
            "profile": asdict(profile), "costs": asdict(costs),
            "reference_equity": portfolio.equity, "prior_close_open_risk": portfolio.open_risk(costs),
            "allocation_priority_known_at": signal_day, "plans": plans,
            "draft_reservations": asdict(reservations), "portfolio_mutated": False,
            "execution_assumed": False, "financial_orders_sent": False, "strategy_evaluation_performed": False,
            "limitations": ["Equity and existing marks are frozen at the prior close; opening revaluation can change actual exposure",
                            "Prior-close priority is supplied explicitly, not optimized against future returns",
                            "Stop prices do not guarantee loss bounds; gaps may exceed planned risk",
                            "Cash-only integer longs in one currency, nominal raw prices only",
                            "No liquidity, queue, corporate-action, tax, FX or broker-specific rounding model",
                            "Data provenance and methodology need independent review before a portfolio backtest"]}
