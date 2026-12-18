"""Invent a multi-session entry, close-based trailing update and downside gap."""

import csv
from datetime import date, timedelta
import importlib.util
import json
from pathlib import Path
import sys


def generate(destination):
    path = Path(destination)
    spec = importlib.util.spec_from_file_location("invented_risk", Path(__file__).with_name("generate_risk.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.generate(path)
    panel = path / "panel.csv"
    with panel.open(newline="") as f:
        rows = list(csv.DictReader(f))
    signal_day = date.fromisoformat(json.loads((path / "universe.json").read_text())["as_of"])
    future_days = []
    day = signal_day
    while len(future_days) < 3:
        day += timedelta(days=1)
        if day.weekday() < 5:
            future_days.append(day)
    with panel.open("a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        for i, day in enumerate(future_days):
            o, h, l, c = [(98.5, 100, 97, 99), (100, 110, 98, 109), (95, 97, 94, 96)][i]
            for symbol, prices in [("LEADER", (o, h, l, c)), ("FLAT", (60, 60, 60, 60)),
                                   ("DECLINE", (55 - .15*i,) * 4)]:
                writer.writerow(dict(zip(list(rows[0]), [day.isoformat(), symbol, "synthetic:"+symbol, *prices, 1000])))
    calendar = path / "sessions.csv"
    with calendar.open() as f:
        sessions = [row["date"] for row in csv.DictReader(f)]
    for day in future_days:
        if day.isoformat() not in sessions:
            sessions.append(day.isoformat())
    calendar.write_text("date\n" + "\n".join(sessions) + "\n", encoding="utf-8")
    base_universe = json.loads((path / "universe.json").read_text())
    seed = date.fromisoformat(sessions[sessions.index(signal_day.isoformat())-1])
    snapshots = []
    for day in [seed, signal_day, *future_days]:
        snapshot = dict(base_universe, as_of=day.isoformat(), available_as_of=day.isoformat(),
                        allocation_priority=[m["security_id"] for m in base_universe["members"]])
        snapshots.append(snapshot)
    fixture = {"schema_version": 1, "data_kind": "synthetic", "source": "All account values, bars and dates are invented for software verification",
               "price_basis": "raw", "currency": "USD", "corporate_events": [],
               "securities": {m["symbol"]: {"security_id": m["security_id"], "issuer_id": "synthetic:issuer:"+m["symbol"]}
                              for m in base_universe["members"]},
               "initial_portfolio": {"as_of": seed.isoformat(), "cash": "100000", "positions": []},
               "universes": snapshots}
    (path / "fixture.json").write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"data_kind": "synthetic", "start": signal_day.isoformat(), "end": future_days[-1].isoformat(), "seed": seed.isoformat()}))


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) == 2 else "outputs/synthetic_engine")
