"""Add an explicitly invented portfolio, priority and next opening to the VCP demo."""

from datetime import date, timedelta
import importlib.util
import json
from pathlib import Path
import sys


def generate(destination):
    path = Path(destination)
    spec = importlib.util.spec_from_file_location("invented_vcp", Path(__file__).with_name("generate_vcp.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.generate(path)
    universe_path = path / "universe.json"
    universe = json.loads(universe_path.read_text())
    universe["currency"] = "USD"
    universe_path.write_text(json.dumps(universe, indent=2) + "\n", encoding="utf-8")
    signal_day = date.fromisoformat(universe["as_of"])
    next_day = signal_day + timedelta(days=1)
    while next_day.weekday() >= 5:
        next_day += timedelta(days=1)
    calendar = path / "sessions.csv"
    calendar.write_text(calendar.read_text() + next_day.isoformat() + "\n", encoding="utf-8")
    snapshot = {"schema_version": 1, "data_kind": "synthetic", "source": "Invented cash account and priority; no user account information",
                "as_of": signal_day.isoformat(), "available_as_of": signal_day.isoformat(),
                "currency": "USD", "price_basis": "raw", "cash": "100000", "positions": [],
                "candidate_priority": [{"security_id": "synthetic:LEADER", "issuer_id": "synthetic:issuer:LEADER"}]}
    (path / "portfolio.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    (path / "openings.csv").write_text("date,symbol,security_id,currency,open\n" +
        f"{next_day.isoformat()},LEADER,synthetic:LEADER,USD,98.5\n", encoding="utf-8")
    print(json.dumps({"data_kind": "synthetic", "signal_as_of": signal_day.isoformat(), "next_session": next_day.isoformat()}))


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) == 2 else "outputs/synthetic_risk")
