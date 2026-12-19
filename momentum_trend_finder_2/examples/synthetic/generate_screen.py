"""Generate invented histories for a screening demonstration; never download data."""

import csv
from datetime import date, timedelta
import json
from pathlib import Path
import sys


def generate(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    days = []
    day = date(2023, 1, 2)
    while len(days) < 300:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    with (destination / "sessions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date"])
        writer.writerows([[d.isoformat()] for d in days])
    with (destination / "panel.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "symbol", "security_id", "open", "high", "low", "close", "volume"])
        for index, day in enumerate(days):
            for symbol, close in [("LEADER", 20 + .22 * index), ("FLAT", 60), ("DECLINE", 100 - .15 * index)]:
                writer.writerow([day.isoformat(), symbol, "synthetic:" + symbol,
                                 round(close, 6), round(close * 1.01, 6),
                                 round(close * .99, 6), round(close, 6), 100000 + index])
    universe = {"schema_version": 1, "as_of": days[-1].isoformat(),
                "available_as_of": days[-1].isoformat(), "data_kind": "synthetic",
                "source": "Invented deterministic example; weekdays include fictional sessions",
                "price_basis": "raw", "prices_same_basis": True,
                "members": [{"symbol": s, "security_id": "synthetic:" + s} for s in ("LEADER", "FLAT", "DECLINE")]}
    (destination / "universe.json").write_text(json.dumps(universe, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"data_kind": "synthetic", "as_of": days[-1].isoformat(), "destination": str(destination)}))


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) == 2 else "outputs/synthetic_screen")
