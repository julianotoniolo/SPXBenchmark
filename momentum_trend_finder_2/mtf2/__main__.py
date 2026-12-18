"""Offline research checks and frozen diagnostics; no financial orders."""

import argparse
import csv
from datetime import date
import json
from pathlib import Path
import zipfile

from .audit import audit_prices
from .archive import audit_gir_archive
from .screen import screen_files
from .vcp import scan_setup_files
from .plans import plan_entry_files
from .risk import json_default
from .engine_io import simulate_fixture_files
from .diagnostic import run_frozen_diagnostic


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
    screen = commands.add_parser("screen-universe", help="Explain a draft technical screen at one session close")
    screen.add_argument("prices", type=Path)
    screen.add_argument("--as-of", type=date.fromisoformat, required=True)
    screen.add_argument("--calendar", type=Path, required=True)
    screen.add_argument("--universe", type=Path, required=True)
    screen.add_argument("--profile", type=Path, required=True)
    screen.add_argument("--output", type=Path)
    setups = commands.add_parser("scan-setups", help="Combine trend and experimental VCP at the close")
    setups.add_argument("prices", type=Path)
    setups.add_argument("--as-of", type=date.fromisoformat, required=True)
    setups.add_argument("--calendar", type=Path, required=True)
    setups.add_argument("--universe", type=Path, required=True)
    setups.add_argument("--profile", type=Path, required=True)
    setups.add_argument("--vcp-profile", type=Path, required=True)
    setups.add_argument("--output", type=Path)
    plans = commands.add_parser("plan-entries", help="Reserve hypothetical next-opening cash and risk; send no orders")
    plans.add_argument("setups", type=Path)
    plans.add_argument("--portfolio", type=Path, required=True)
    plans.add_argument("--openings", type=Path, required=True)
    plans.add_argument("--calendar", type=Path, required=True)
    plans.add_argument("--risk-profile", type=Path, required=True)
    plans.add_argument("--output", type=Path)
    simulation = commands.add_parser("simulate-synthetic", help="Integrate the portfolio engine on invented fixtures only")
    simulation.add_argument("prices", type=Path)
    simulation.add_argument("--fixture", type=Path, required=True)
    simulation.add_argument("--calendar", type=Path, required=True)
    simulation.add_argument("--profile", type=Path, required=True)
    simulation.add_argument("--vcp-profile", type=Path, required=True)
    simulation.add_argument("--risk-profile", type=Path, required=True)
    simulation.add_argument("--engine-profile", type=Path, required=True)
    simulation.add_argument("--start", type=date.fromisoformat, required=True)
    simulation.add_argument("--end", type=date.fromisoformat, required=True)
    simulation.add_argument("--output", type=Path)
    diagnostic = commands.add_parser("run-diagnostic", help="Run one hash-frozen, event-free observed-data diagnostic")
    diagnostic.add_argument("manifest", type=Path)
    diagnostic.add_argument("--expected-sha256", required=True)
    diagnostic.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output:
        if args.command == "run-diagnostic":
            if args.output.exists():
                parser.error("A diagnostic must not overwrite any existing artifact")
            sources = [args.manifest]
        elif args.command == "audit-prices":
            sources = [args.prices, args.metadata, args.calendar]
        elif args.command in ("screen-universe", "scan-setups"):
            sources = [args.prices, args.calendar, args.universe, args.profile]
            if args.command == "scan-setups":
                sources.append(args.vcp_profile)
        elif args.command == "plan-entries":
            sources = [args.setups, args.portfolio, args.openings, args.calendar, args.risk_profile]
        elif args.command == "simulate-synthetic":
            sources = [args.prices, args.fixture, args.calendar, args.profile,
                       args.vcp_profile, args.risk_profile, args.engine_profile]
        else:
            sources = [args.archive]
        if any(p is not None and
               (args.output.resolve() == p.resolve()
                or (args.output.exists() and p.exists() and args.output.samefile(p)))
               for p in sources):
            parser.error("The output must not overwrite any input file")
    try:
        if args.command == "audit-prices":
            report = audit_prices(args.prices, start=args.start, as_of=args.as_of,
                                  metadata_path=args.metadata, calendar_path=args.calendar)
        elif args.command == "audit-gir-archive":
            report = audit_gir_archive(args.archive, expected_sha256=args.expected_sha256)
        elif args.command == "screen-universe":
            report = screen_files(args.prices, calendar_path=args.calendar,
                                  universe_path=args.universe, profile_path=args.profile,
                                  as_of=args.as_of)
        elif args.command == "scan-setups":
            report = scan_setup_files(args.prices, calendar_path=args.calendar,
                                      universe_path=args.universe, profile_path=args.profile,
                                      vcp_profile_path=args.vcp_profile, as_of=args.as_of)
        elif args.command == "plan-entries":
            report = plan_entry_files(args.setups, portfolio_path=args.portfolio,
                                      openings_path=args.openings, calendar_path=args.calendar,
                                      risk_profile_path=args.risk_profile)
        elif args.command == "run-diagnostic":
            report = run_frozen_diagnostic(args.manifest, expected_sha256=args.expected_sha256)
        else:
            report = simulate_fixture_files(args.prices, fixture_path=args.fixture, calendar_path=args.calendar,
                profile_path=args.profile, vcp_profile_path=args.vcp_profile,
                risk_profile_path=args.risk_profile, engine_profile_path=args.engine_profile,
                start=args.start, end=args.end)
        rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False, default=json_default) + "\n"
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
