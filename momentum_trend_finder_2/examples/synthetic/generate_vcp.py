"""Invent a full panel with a contracting pattern and a closing breakout."""

import csv
from datetime import date, timedelta
import json
from pathlib import Path
import sys


def generate(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    days, day = [], date(2023, 1, 2)
    while len(days) < 300:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    knots = [(0, 99), (2, 100), (9, 80), (16, 98), (23, 88),
             (29, 97), (34, 92), (39, 96), (40, 98)]
    base = {}
    for (start, a), (end, b) in zip(knots, knots[1:]):
        for i in range(start, end + 1):
            base[i] = a + (b - a) * (i - start) / (end - start)
    with (destination / "sessions.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date"])
        writer.writerows([[d.isoformat()] for d in days])
    with (destination / "panel.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "symbol", "security_id", "open", "high", "low", "close", "volume"])
        for i, d in enumerate(days):
            leader = 20 + .3 * i if i < 259 else base[i - 259]
            for symbol, value in [("LEADER", leader), ("FLAT", 60), ("DECLINE", 100 - .15 * i)]:
                volume = 400 if symbol == "LEADER" and 296 <= i <= 298 else 1000
                if symbol == "LEADER" and i == 299:
                    volume = 1800
                writer.writerow([d.isoformat(), symbol, "synthetic:" + symbol,
                                 round(value, 8), round(value, 8), round(value, 8), round(value, 8), volume])
    universe = {"schema_version": 1, "as_of": days[-1].isoformat(),
                "available_as_of": days[-1].isoformat(), "data_kind": "synthetic",
                "source": "Invented pattern and weekday calendar; no observed market data",
                "price_basis": "raw", "prices_same_basis": True,
                "members": [{"symbol": s, "security_id": "synthetic:" + s} for s in ("LEADER", "FLAT", "DECLINE")]}
    (destination / "universe.json").write_text(json.dumps(universe, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"data_kind": "synthetic", "as_of": days[-1].isoformat(), "destination": str(destination)}))


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) == 2 else "outputs/synthetic_vcp")
