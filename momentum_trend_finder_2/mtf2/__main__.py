"""Command-line entry point. Only offline audits are available."""

import argparse
import csv
from datetime import date
import json
from pathlib import Path
import zipfile

from .audit import audit_prices
from .archive import audit_gir_archive


def main(argv=None):
    parser = argparse.ArgumentParser(description="MTF 2.0: offline research data checks")
    commands = parser.add_subparsers(dest="command", required=True)
    prices = commands.add_parser("audit-prices", help="Inspect a frozen daily OHLCV CSV")
    prices.add_argument("prices", type=Path)
    prices.add_argument("--start", type=date.fromisoformat, required=True)
    prices.add_argument("--as-of", type=date.fromisoformat, required=True)
    prices.add_argument("--metadata", type=Path)
    prices.add_argument("--calendar", type=Path)
    prices.add_argument("--output", type=Path)
    archive = commands.add_parser("audit-gir-archive", help="Inspect a frozen GIR ZIP without running its code")
    archive.add_argument("archive", type=Path)
    archive.add_argument("--expected-sha256")
    archive.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output:
        sources = ([args.prices, args.metadata, args.calendar]
                   if args.command == "audit-prices" else [args.archive])
        if any(p is not None and
               (args.output.resolve() == p.resolve()
                or (args.output.exists() and p.exists() and args.output.samefile(p)))
               for p in sources):
            parser.error("The output must not overwrite any input file")
    try:
        if args.command == "audit-prices":
            report = audit_prices(args.prices, start=args.start, as_of=args.as_of,
                                  metadata_path=args.metadata, calendar_path=args.calendar)
        else:
            report = audit_gir_archive(args.archive, expected_sha256=args.expected_sha256)
        rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
        else:
            print(rendered, end="")
    except (OSError, ValueError, csv.Error, zipfile.BadZipFile, KeyError) as exc:
        parser.error(str(exc))
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
