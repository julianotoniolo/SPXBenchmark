"""Compare frozen M05 observations with pinned MIT pattern descriptors.

No portfolio, orders, return calculation or parameter search. The reference is
observed at the same prior close used to freeze the original M05 formation.
"""
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys

from mtf2.diagnostic import verify_freeze
from mtf2.plans import _day, _table
from mtf2.screen import Bar, _history, _finite

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT/"third_party/tradermonty_vcp"
WORKER = ROOT/"experiments/tradermonty_worker.py"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def implementation_receipt():
    paths = [ROOT/"experiments/__init__.py", Path(__file__).resolve(), WORKER,
             VENDOR/"UPSTREAM.json"]
    origin = json.loads((VENDOR/"UPSTREAM.json").read_bytes())
    paths += [VENDOR/item["local_path"] for item in origin["files"]]
    for item in origin["files"]:
        path = (VENDOR/item["local_path"]).resolve()
        if not path.is_relative_to(VENDOR) or digest(path.read_bytes()) != item["sha256"]:
            raise ValueError("Changed pinned MIT source")
    return {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in paths}


def observe_reference(histories, *, sessions, observations):
    """observations are (screening_date, symbol); formation ends one session earlier."""
    days = list(sessions)
    if days != sorted(set(days)) or any(type(d) is not date for d in days):
        raise ValueError("Ordered unique reference sessions required")
    if len(observations) != len(set(observations)):
        raise ValueError("Duplicate observation key")
    if not observations:
        raise ValueError("Explicit comparison observations required")
    implementation_receipt()
    prefix_end = max(day for day, symbol in observations)
    indexes = {s: _history(tuple(histories[s]), set(days), prefix_end) for s in {s for _, s in observations}}
    records, labels = [], []
    for day, symbol in observations:
        if day not in days or days.index(day) < 200:
            raise ValueError("At least 200 complete prior sessions required")
        prior = days[:days.index(day)]
        expected = prior[-200:]
        if any(d not in indexes[symbol] for d in expected):
            raise ValueError("Missing observation in the common formation/MA prefix")
        bars = [indexes[symbol][d] for d in expected]
        if any(b.volume <= 0 for b in bars):
            raise ValueError("Unknown liquidity/volume is not evidence of a pattern")
        window = bars[-120:]
        history = [{"date": str(b.session), "open": b.open, "high": b.high,
                    "low": b.low, "close": b.close, "volume": b.volume} for b in reversed(window)]
        key = str(day)+"|"+symbol
        records.append({"key": key, "history": history,
                        "sma50": statistics.fmean(b.close for b in bars[-50:]),
                        "sma200": statistics.fmean(b.close for b in bars)})
        labels.append({"key": key, "as_of": str(day), "symbol": symbol,
                       "formation_as_of": str(prior[-1]), "reference_window_start": str(window[0].session),
                       "reference_window_sessions": 120})
    sha = digest((VENDOR/"UPSTREAM.json").read_bytes())
    process = subprocess.run([sys.executable, "-I", str(WORKER), sha],
        input=json.dumps({"records": records}, allow_nan=False), text=True,
        capture_output=True, cwd=ROOT)
    if process.returncode:
        raise ValueError("Pinned reference worker failed: "+process.stderr[-2000:])
    result = json.loads(process.stdout)
    if [r["key"] for r in result["records"]] != [r["key"] for r in labels]:
        raise ValueError("Worker observation identities/order changed")
    return [dict(label, reference=output) for label, output in zip(labels, result["records"])]


def compare_frozen_files(experiment_path, *, expected_sha256):
    """Verify a new experiment receipt, then reuse original data/results read-only."""
    path = Path(experiment_path)
    raw = path.read_bytes()
    if digest(raw) != expected_sha256:
        raise ValueError("Comparison freeze hash mismatch")
    spec = json.loads(raw)
    if (spec.get("schema_version") != 1 or spec.get("experiment_kind") != "pattern_comparison_only"
            or spec.get("financial_backtest_enabled") is not False
            or spec.get("reference_lookback_sessions") != 120
            or spec.get("reference_formation_lag_sessions") != 1
            or spec.get("parameter_search") is not False):
        raise ValueError("Explicit descriptor-only comparison scope required")
    if spec["implementation_sha256"] != implementation_receipt():
        raise ValueError("Comparison code differs from its pre-scan freeze")
    scope, inputs, data_receipt = verify_freeze(spec["data_execution_freeze"],
                                              expected_sha256=spec["data_execution_sha256"])
    baseline_raw = Path(spec["baseline_result"]).read_bytes()
    if digest(baseline_raw) != spec["baseline_result_sha256"]:
        raise ValueError("Original diagnostic result changed")
    baseline = json.loads(baseline_raw)
    if (baseline.get("status") != "PASS" or baseline.get("data_kind") != "market"
            or baseline.get("start") != scope["start"] or baseline.get("end") != scope["end"]
            or baseline.get("freeze_receipt", {}).get("execution_sha256") != spec["data_execution_sha256"]
            or baseline.get("scope") != scope):
        raise ValueError("Original diagnostic result does not match the frozen scope/data receipt")
    sessions = [_day(r["date"]) for r in _table(inputs["sessions.csv"], {"date"})]
    histories = {s: [] for s in scope["symbols"]}
    registry = json.loads(inputs["fixture.json"])["securities"]
    fields = {"date", "symbol", "security_id", "open", "high", "low", "close", "volume"}
    for row in _table(inputs["prices.csv"], fields):
        s = row["symbol"]
        if s not in registry or row["security_id"] != registry[s]["security_id"]:
            raise ValueError("Frozen quote identity mismatch")
        histories[s].append(Bar(_day(row["date"]), *[_finite(row[k], positive=True)
            for k in ("open", "high", "low", "close", "volume")]))
    original = {}
    for signal in baseline["signals"]:
        day = _day(signal["session"])
        if str(day) < scope["start"]:
            continue
        if str(day) > scope["end"]:
            raise ValueError("Original observations beyond the experiment")
        for row in signal["screen"]["results"]:
            key = (day, row["symbol"])
            if key in original:
                raise ValueError("Duplicate baseline observation")
            original[key] = row
    observations = [(d, s) for d in sessions if scope["start"] <= str(d) <= scope["end"]
                    for s in scope["symbols"]]
    if set(original) != set(observations):
        raise ValueError("Missing/extra original M05 observations")
    results = observe_reference(histories, sessions=sessions, observations=observations)
    counts = Counter()
    examples = {}
    for row, key in zip(results, observations):
        prior = original[key]
        mit = row["reference"]["pattern"]
        old = prior["vcp"]["setup"]["price_geometry_match"]
        new = mit["valid_vcp"]
        if (mit.get("data_available") is False or mit.get("error") in
                ("Insufficient data (need 30+ days)", "Insufficient data in lookback window")):
            new = None
        group = ("UNKNOWN" if old is None or new is None else
                 "BOTH" if old and new else "MTF_ONLY" if old else "MIT_ONLY" if new else "NEITHER")
        row.update({"mtf_geometry_match": old, "mit_geometry_match": new, "comparison_group": group,
            "mtf_setup_match": prior["vcp"]["setup"]["matched"],
            "mtf_entry_candidate": prior["entry_candidate"], "trend_match": prior["technical_match"],
            "mtf_pivot": prior["vcp"]["setup"]["pivot"],
            "mtf_final_low": prior["vcp"]["setup"]["final_low"]})
        counts[group] += 1
        counts["observations"] += 1
        counts["mtf_geometry_matches"] += old is True
        counts["mit_geometry_matches"] += new is True
        counts["trend_matches"] += prior["technical_match"] is True
        counts["mit_geometry_and_trend"] += new is True and prior["technical_match"] is True
        counts["original_entry_candidates"] += prior["entry_candidate"] is True
        examples.setdefault(group, {k: row[k] for k in ("key", "as_of", "symbol", "formation_as_of")})
    return {"schema_version": 1, "comparison_id": spec["comparison_id"], "status": "PASS",
            "report_kind": "offline_geometry_comparison", "scope": scope,
            "experiment_sha256": digest(raw), "implementation_sha256": implementation_receipt(),
            "data_receipt": data_receipt, "baseline_result_sha256": digest(baseline_raw),
            "counts": dict(counts), "examples": examples, "results": results,
            "market_backtest_performed": False, "financial_returns_calculated": False,
            "detector_comparison_performed": True, "independent_labels_available": False,
            "upstream_defaults_unchanged": True, "financial_orders_sent": False,
            "limitations": ["Observed geometry at t-1; no reference entry/fill rule was defined",
                "Different detectors/default windows (MTF 100, MIT 120); this is not a controlled parameter ablation",
                "MIT volume descriptors run on that same t-1 120-bar window; newest formation bar is excluded from its recent-volume numerator but included in its 50-bar reference",
                "Execution-state descriptor is observed at the formation close, not at the following opening",
                "Upstream extremes are retrospective within the observed prefix; their extreme dates are not historical confirmation timestamps",
                "Agreement or more matches is not accuracy, recall, profitability, or out-of-sample evidence",
                "Original data are a six-symbol convenience cohort; selection/survivorship limitations persist"]}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("Do not overwrite an existing artifact")
    try:
        spec = json.loads(args.experiment.read_bytes())
        protected = [args.experiment, Path(spec["data_execution_freeze"]), Path(spec["baseline_result"])]
        if any(args.output.resolve() == p.resolve() for p in protected):
            raise ValueError("Output would overwrite an experiment input")
        report = compare_frozen_files(args.experiment, expected_sha256=args.expected_sha256)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
