"""Frozen synthetic-fixture adapter for the chronological integration engine."""

import hashlib
import json
from pathlib import Path

from .engine import EngineProfile, simulate_synthetic_portfolio
from .plans import _day, _table
from .risk import CostModel, Portfolio, Position, RiskProfile
from .screen import Bar, TrendProfile, _finite
from .vcp import VcpProfile


def simulate_fixture_files(prices_path, *, fixture_path, calendar_path, profile_path,
                           vcp_profile_path, risk_profile_path, engine_profile_path, start, end):
    paths = {"prices": Path(prices_path), "fixture": Path(fixture_path), "calendar": Path(calendar_path),
             "trend_profile": Path(profile_path), "vcp_profile": Path(vcp_profile_path),
             "risk_profile": Path(risk_profile_path), "engine_profile": Path(engine_profile_path)}
    raw = {key: path.read_bytes() for key, path in paths.items()}
    fixture = json.loads(raw["fixture"])
    if (not isinstance(fixture, dict) or type(fixture.get("schema_version")) is not int
            or fixture["schema_version"] != 1 or fixture.get("data_kind") != "synthetic"):
        raise ValueError("Only an explicitly synthetic fixture is allowed; market runs remain disabled")
    if fixture.get("price_basis") != "raw" or not isinstance(fixture.get("currency"), str) or not fixture["currency"].strip():
        raise ValueError("Fixture requires raw prices and one explicit currency")
    if fixture.get("corporate_events") != []:
        raise ValueError("Corporate events require a separate validated event model")

    def profile(key, cls):
        config = json.loads(raw[key])
        if (not isinstance(config, dict) or type(config.get("schema_version")) is not int
                or config["schema_version"] != 1 or config.get("methodology_status") != "draft"
                or not isinstance(config.get("parameters"), dict)
                or set(config["parameters"]) != set(cls.__dataclass_fields__)):
            raise ValueError(f"Expected a complete draft profile: {key}")
        return cls(**config["parameters"]), config

    trend, _ = profile("trend_profile", TrendProfile)
    vcp, _ = profile("vcp_profile", VcpProfile)
    risk, config = profile("risk_profile", RiskProfile)
    if not isinstance(config.get("costs"), dict) or set(config["costs"]) != set(CostModel.__dataclass_fields__):
        raise ValueError("Declare all cost assumptions")
    costs = CostModel(**config["costs"])
    engine, _ = profile("engine_profile", EngineProfile)
    sessions = [_day(row["date"]) for row in _table(raw["calendar"], {"date"})]
    registry = fixture.get("securities")
    if not isinstance(registry, dict):
        raise ValueError("A stable security registry is required")
    histories = {symbol: [] for symbol in registry}
    columns = {"date", "symbol", "security_id", "open", "high", "low", "close", "volume"}
    for row in _table(raw["prices"], columns):
        day = _day(row["date"])
        if day > end:
            continue
        symbol = row["symbol"]
        if symbol not in registry or row["security_id"] != registry[symbol]["security_id"]:
            raise ValueError("Quote identity differs from the stable fixture registry")
        values = [_finite(row[key], positive=key != "volume") for key in ("open", "high", "low", "close", "volume")]
        histories[symbol].append(Bar(day, *values))
    universe_records = fixture.get("universes")
    if not isinstance(universe_records, list):
        raise ValueError("Provide independently dated universe snapshots")
    universes = {}
    for universe in universe_records:
        if not isinstance(universe, dict):
            raise ValueError("Invalid dated universe")
        day = _day(universe.get("as_of"))
        if day > end:
            continue
        if day in universes:
            raise ValueError("Duplicate universe snapshot date")
        if universe.get("currency") != fixture["currency"]:
            raise ValueError("A currency mismatch cannot be repaired silently")
        universes[day] = universe
    initial = fixture.get("initial_portfolio")
    if not isinstance(initial, dict) or set(initial) != {"as_of", "cash", "positions"} or not isinstance(initial["positions"], list):
        raise ValueError("Provide the explicit initial portfolio state")
    positions = []
    for item in initial["positions"]:
        if not isinstance(item, dict) or set(item) != set(Position.__dataclass_fields__):
            raise ValueError("Invalid initial position schema")
        positions.append(Position(**dict(item, entry_session=_day(item["entry_session"]), as_of=_day(item["as_of"]))))
    portfolio = Portfolio(_day(initial["as_of"]), initial["cash"], tuple(positions))
    report = simulate_synthetic_portfolio(histories, sessions=sessions, universe_by_date=universes,
        securities=registry, initial_portfolio=portfolio, start=start, end=end,
        trend_profile=trend, vcp_profile=vcp, risk_profile=risk, costs=costs,
        engine_profile=engine, data_kind=fixture["data_kind"])
    report["inputs"] = {key: {"filename": paths[key].name, "sha256": hashlib.sha256(value).hexdigest()}
                        for key, value in raw.items()}
    return report
