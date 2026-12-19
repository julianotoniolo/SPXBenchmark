"""Read GIR archive data and receipts without importing archived programs."""

from collections import Counter
import csv
from datetime import date
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import zipfile

from .audit import Findings, PRICE_COLUMNS, audit_prices


def _json(archive, name):
    return json.loads(archive.read(name).decode("utf-8"))


def _member_hash(archive, name):
    digest = hashlib.sha256()
    with archive.open(name) as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _archive_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iso(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Archive dates must use YYYY-MM-DD")
    return parsed


def _frozen_receipts(archive, prefix):
    manifests = [(prefix + "protocol_freeze.json", "sha256")]
    manifests += [(name, None) for name in archive.namelist()
                  if name.endswith("/implementation_freeze.json")]
    summaries = []
    for name, container in manifests:
        data = _json(archive, name)
        hashes = data[container] if container else data.get("sha256", data)
        base = name.rsplit("/", 1)[0] + "/"
        missing, changed = [], []
        checked = 0
        if not isinstance(hashes, dict) or not hashes:
            raise ValueError("Invalid hash receipt: " + name)
        for relative, expected in hashes.items():
            if not isinstance(expected, str) or len(expected) != 64:
                raise ValueError("Invalid SHA-256 receipt: " + relative)
            target = base + relative
            if target not in archive.namelist():
                missing.append(relative)
            else:
                checked += 1
                if _member_hash(archive, target) != expected:
                    changed.append(relative)
        summaries.append({"receipt": name, "declared_files": len(hashes),
                          "checked_files": checked, "missing": missing, "changed": changed})
    return summaries


def _rows(archive, name, required=("date",)):
    with archive.open(name) as zipped:
        with gzip.GzipFile(fileobj=zipped) as uncompressed:
            with io.TextIOWrapper(uncompressed, encoding="utf-8", newline="") as text:
                reader = csv.DictReader(text, strict=True)
                header = reader.fieldnames or []
                if len(set(header)) != len(header) or not set(required) <= set(header):
                    raise ValueError("Invalid CSV columns: " + name)
                for row in reader:
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError("CSV row width differs from header: " + name)
                    yield row


def _csv_bytes(columns, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def _quality(row):
    """Separate explicit missing observations from invalid numeric observations."""
    values = {}
    absent = 0
    invalid = False
    for key in ("open", "high", "low", "close"):
        raw = (row.get(key) or "").strip()
        if raw.lower() in {"", "nan", "na", "null"}:
            absent += 1
            continue
        try:
            number = float(raw)
            if not math.isfinite(number) or number <= 0:
                invalid = True
            values[key] = number
        except (ValueError, OverflowError):
            invalid = True
    if invalid:
        price_state = "invalid_ohlc_number"
    elif absent:
        price_state = "missing_all_ohlc" if absent == 4 else "missing_partial_ohlc"
    elif not (values["low"] <= min(values["open"], values["close"])
              <= max(values["open"], values["close"]) <= values["high"]):
        price_state = "invalid_ohlc_range"
    else:
        price_state = "valid_ohlc"
    raw = (row.get("volume") or "").strip()
    if raw.lower() in {"", "nan", "na", "null"}:
        volume_state = "missing_volume"
    else:
        try:
            volume = float(raw)
            volume_state = ("invalid_volume" if not math.isfinite(volume) or volume < 0
                            else "zero_volume" if volume == 0 else "valid_volume")
        except (ValueError, OverflowError):
            volume_state = "invalid_volume"
    return price_state, volume_state


def audit_gir_archive(path, *, expected_sha256=None):
    """Audit data structure and internal consistency, never portfolio performance."""
    digest = _archive_hash(path)
    findings = Findings()
    if expected_sha256 is None:
        findings.add("blocker", "archive_identity_unpinned", "No previously recorded archive hash supplied")
    elif expected_sha256 != digest:
        findings.add("error", "archive_hash_mismatch", "Archive differs from the supplied identity")
        return {"schema_version": 1, "status": "FAIL", "archive_sha256": digest,
                "issue_counts": dict(findings.counts), "issues": findings.items,
                "economic_certification": False, "strategy_evaluation_performed": False}
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate ZIP member names make the archive ambiguous")
        candidates = [n.rsplit("/", 1)[0] + "/" for n in names
                      if n.endswith("/protocol_freeze.json")
                      and n.rsplit("/", 1)[0] + "/data/quotes.csv.gz" in names]
        if len(candidates) != 1:
            raise ValueError("Expected one GIR data root with frozen receipts")
        prefix = candidates[0]
        crc_bad = archive.testzip()
        if crc_bad:
            raise ValueError("ZIP checksum failure: " + crc_bad)
        receipts = _frozen_receipts(archive, prefix)
        integrity_ok = all(not r["missing"] and not r["changed"] for r in receipts)
        if not integrity_ok:
            findings.add("error", "frozen_receipt_mismatch", "Missing or modified files in frozen receipts")
        calendar = _json(archive, prefix + "data/evaluation_dates.json")
        if not isinstance(calendar, list) or not calendar:
            raise ValueError("The internal calendar must be a nonempty list")
        for day in calendar:
            _iso(day)
        if calendar != sorted(set(calendar)):
            raise ValueError("The internal calendar has duplicate or unsorted dates")
        dates = set(calendar)
        protocol = _json(archive, prefix + "protocol.json")
        start, end = protocol["windows"]["full_10y"]
        if _iso(start) > _iso(end):
            raise ValueError("Invalid research window")
        if start not in dates or end not in dates:
            raise ValueError("Research-window boundaries are absent from the internal calendar")
        scope_dates = [d for d in calendar if start <= d <= end]
        membership_raw = _json(archive, prefix + "data/membership.json")
        if not isinstance(membership_raw, dict) or set(membership_raw) != dates:
            raise ValueError("Membership and calendar dates differ")
        membership = {}
        for day, symbols in membership_raw.items():
            if (not isinstance(symbols, list) or not all(isinstance(s, str) and s for s in symbols)
                    or len(symbols) != len(set(symbols))):
                raise ValueError("Invalid or duplicate historical members: " + day)
            membership[day] = set(symbols)
        eligible = {}
        eligible_columns = None
        for row in _rows(archive, prefix + "data/history_eligible.csv.gz"):
            day = row.pop("date")
            _iso(day)
            if day in eligible or day not in dates:
                raise ValueError("Unexpected or duplicate eligibility date: " + day)
            if any(v not in {"True", "False"} for v in row.values()):
                raise ValueError("Eligibility values must be explicit booleans")
            if eligible_columns is None:
                eligible_columns = set(row)
            elif set(row) != eligible_columns:
                raise ValueError("Inconsistent eligibility columns")
            eligible[day] = {t for t, v in row.items() if v == "True"}
        if set(eligible) != dates:
            raise ValueError("Eligibility and calendar dates differ")
        expected_member_points = sum(len(membership[d]) for d in scope_dates)
        expected_by_year = Counter()
        for day in scope_dates:
            expected_by_year[day[:4]] += len(membership[day])
        quality = Counter()
        member_quality = Counter()
        basis = Counter()
        symbols = set()
        observed = set()
        complete_member = set()
        complete_member_ohlcv = set()
        observed_eligible_bad = set()
        last = {}
        duplicate_points = 0
        out_of_calendar = 0
        unordered = 0
        count = 0
        zero_volume_members = []
        for row in _rows(archive, prefix + "data/quotes.csv.gz",
                         required=("date", "ticker", "basis", "open", "high", "low", "close", "volume")):
            count += 1
            ticker, day, price_basis = row["ticker"], row["date"], row["basis"]
            if not ticker or not price_basis:
                raise ValueError("Empty symbol or adjustment basis")
            _iso(day)
            key = (ticker, day, price_basis)
            series = (ticker, price_basis)
            duplicate_points += key in observed
            observed.add(key)
            if series in last and day < last[series]:
                unordered += 1
            last[series] = day
            out_of_calendar += day not in dates
            symbols.add(ticker)
            basis[price_basis] += 1
            price_state, volume_state = _quality(row)
            quality[price_state] += 1
            quality[volume_state] += 1
            if start <= day <= end and ticker in membership.get(day, set()):
                member_quality[price_state] += 1
                member_quality[volume_state] += 1
                if volume_state == "zero_volume" and len(zero_volume_members) < 20:
                    zero_volume_members.append({"date": day, "ticker": ticker,
                                                "history_eligible": ticker in eligible.get(day, set())})
                if price_state == "valid_ohlc":
                    complete_member.add((day, ticker))
                    if volume_state in {"valid_volume", "zero_volume"}:
                        complete_member_ohlcv.add((day, ticker))
                if (ticker in eligible.get(day, set()) and
                        (price_state != "valid_ohlc" or volume_state not in {"valid_volume", "zero_volume"})):
                    observed_eligible_bad.add((day, ticker))
        if duplicate_points or out_of_calendar or unordered:
            findings.add("error", "quote_index", "Duplicate, out-of-calendar or unordered quote points")
        if count == 0:
            findings.add("error", "empty_quotes", "The archive contains no quote rows")
        if any(quality[k] for k in ("invalid_ohlc_number", "invalid_ohlc_range", "invalid_volume")):
            findings.add("error", "invalid_quotes", "Invalid numbers or impossible OHLC ranges exist")
        if observed_eligible_bad:
            findings.add("error", "eligible_quote_invalid", "Readiness flag permits an incomplete quote")
        if set(eligible_columns or ()) != symbols:
            findings.add("error", "eligibility_symbols", "Quote and eligibility symbols differ")
        missing = []
        missing_by_symbol = Counter()
        missing_by_year = Counter()
        missing_spans = {}
        ready_missing = 0
        for day in scope_dates:
            for ticker in sorted(membership[day]):
                if (day, ticker) not in complete_member:
                    missing_by_symbol[ticker] += 1
                    missing_by_year[day[:4]] += 1
                    span = missing_spans.setdefault(ticker, {"first": day, "last": day})
                    span["last"] = day
                    ready_missing += ticker in eligible[day]
                    if len(missing) < 20:
                        missing.append({"date": day, "ticker": ticker})
        price_gaps = expected_member_points - len(complete_member)
        volume_gaps = len(complete_member) - len(complete_member_ohlcv)
        if price_gaps or volume_gaps:
            findings.add("blocker", "member_quote_gaps", "Historical members have incomplete OHLCV observations")
        if ready_missing:
            findings.add("error", "eligible_price_missing", "Readiness flag permits an absent member price")
        benchmarks = {}
        calendar_csv = "date\n" + "\n".join(calendar) + "\n"
        with tempfile.TemporaryDirectory(prefix="mtf2-data-audit-") as temporary:
            target = Path(temporary)
            reference = target / "sessions.csv"
            reference.write_text(calendar_csv, encoding="utf-8")
            for ticker in ("SPY", "QQQ", "SPMO", "FFTY"):
                member = prefix + f"data/benchmarks/{ticker}.csv"
                if member not in names:
                    benchmarks[ticker] = {"status": "NOT_INCLUDED"}
                    continue
                raw = archive.read(member)
                snapshot = target / f"{ticker}.csv"
                snapshot.write_bytes(raw)
                full_result = audit_prices(snapshot, start=_iso(calendar[0]), as_of=_iso(calendar[-1]),
                                           calendar_path=reference)
                reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
                columns = reader.fieldnames or []
                if not PRICE_COLUMNS <= set(columns) or len(columns) != len(set(columns)):
                    raise ValueError("Invalid benchmark CSV columns: " + ticker)
                values = list(reader)
                for row in values:
                    if None in row or any(v is None for v in row.values()):
                        raise ValueError("Invalid benchmark CSV row width: " + ticker)
                    _iso(row["date"])
                research_values = [row for row in values if start <= row["date"] <= end]
                selected = target / f"{ticker}_research_window.csv"
                selected.write_bytes(_csv_bytes(columns, research_values))
                research_result = audit_prices(selected, start=_iso(start), as_of=_iso(end),
                                               calendar_path=reference)
                if research_result["status"] == "FAIL":
                    findings.add("error", "benchmark_structure", f"{ticker} fails snapshot checks")
                elif full_result["status"] == "FAIL":
                    findings.add("blocker", "benchmark_prehistory_review",
                                 f"{ticker}: full-snapshot issues outside research scope; review availability and warmup")
                alias = (all(all(row[k] == row["adjusted_" + k]
                                 for k in ("open", "high", "low", "close")) for row in values)
                         if all("adjusted_" + k in columns for k in ("open", "high", "low", "close"))
                         else None)
                complete = [row for row in values if _quality(row)[0] == "valid_ohlc"]
                missing_quotes = [row for row in values if _quality(row)[0] != "valid_ohlc"]
                zero_volume = [row for row in research_values if _quality(row)[1] == "zero_volume"]
                if zero_volume:
                    findings.add("warning", "benchmark_zero_volume",
                                 f"{ticker}: {len(zero_volume)} zero-volume rows in research scope")
                benchmarks[ticker] = {
                    "status": research_result["status"],
                    "full_snapshot_audit": full_result,
                    "research_window_audit": research_result,
                    "diagnostic_projection": {"method": "Explicit date slice; no prices filled or repaired",
                                              "source_sha256": hashlib.sha256(raw).hexdigest(),
                                              "start": start, "end": end,
                                              "source_rows": len(values), "selected_rows": len(research_values)},
                    "ohlc_equals_adjusted_aliases": alias,
                    "first_complete_ohlc_date": complete[0]["date"] if complete else None,
                    "complete_warmup_rows_before_research": sum(row["date"] < start for row in complete),
                    "missing_ohlc_rows_full_snapshot": len(missing_quotes),
                    "missing_ohlc_span_full_snapshot": [missing_quotes[0]["date"], missing_quotes[-1]["date"]]
                    if missing_quotes else [],
                    "research_zero_volume_rows": len(zero_volume),
                    "research_zero_volume_span": [zero_volume[0]["date"], zero_volume[-1]["date"]]
                    if zero_volume else [],
                }
        findings.add("blocker", "independent_calendar_pending", "Calendar is an internal archive reference")
        findings.add("blocker", "economic_reviews_pending", "Source versions, adjustments and corporate events remain uncertified")
        if benchmarks["FFTY"]["status"] == "NOT_INCLUDED":
            findings.add("blocker", "ffty_not_in_archive", "Complementary FFTY series is not in this package")
        return {
            "schema_version": 1, "audit_kind": "gir_frozen_archive_intake",
            "status": findings.status(), "archive_sha256": digest,
            "archive_file_count": len(names), "crc_status": "PASS",
            "archive_identity_pinned": expected_sha256 is not None,
            "frozen_file_integrity_status": "PASS" if integrity_ok else "FAIL",
            "frozen_receipts": receipts,
            "calendar": {"sessions": len(calendar), "first": calendar[0], "last": calendar[-1],
                         "independent_exchange_verification": False},
            "research_scope": {"start": start, "end": end, "sessions": len(scope_dates)},
            "quotes": {"rows": count, "symbols": len(symbols), "basis_counts": dict(basis),
                       "quality_counts": dict(quality), "duplicate_points": duplicate_points,
                       "out_of_calendar": out_of_calendar, "unordered_points": unordered,
                       "rectangular_grid": count == len(symbols) * len(calendar) and not duplicate_points
                       and not out_of_calendar and len(basis) == 1},
            "member_coverage": {"expected_member_days": expected_member_points,
                                "complete_ohlc_member_days": len(complete_member),
                                "complete_ohlcv_member_days": len(complete_member_ohlcv),
                                "missing_ohlc_member_days": price_gaps,
                                "missing_volume_on_complete_ohlc_days": volume_gaps,
                                "ohlc_coverage_pct": 100 * len(complete_member) / expected_member_points
                                if expected_member_points else None,
                                "quality_counts": dict(member_quality),
                                "zero_volume_member_examples": zero_volume_members,
                                "ready_missing_or_invalid_quote_points": len(observed_eligible_bad),
                                "ready_missing_price_points": ready_missing,
                                "missing_by_symbol": dict(missing_by_symbol.most_common()),
                                "missing_spans_by_symbol": missing_spans,
                                "missing_examples": missing,
                                "by_year": {year: {"expected_member_days": total,
                                                   "missing_ohlc_member_days": missing_by_year[year]}
                                            for year, total in sorted(expected_by_year.items())}},
            "benchmarks": benchmarks,
            "unreconciled_terminal_markers": _json(archive, prefix + "data/terminal.json"),
            "issue_counts": dict(findings.counts), "issues": findings.items,
            "economic_certification": False, "strategy_evaluation_performed": False,
            "limitations": ["Frozen hashes establish internal integrity, not economic correctness",
                            "Coverage uses the archived membership and internal calendar",
                            "Full-snapshot benchmark errors are retained separately from research-window checks",
                            "Indicator warmup requirements and historical execution liquidity are not certified",
                            "No source download, price repair, replay, training or orders",
                            "Archived Python programs are read as bytes for hashing, never executed"],
        }
