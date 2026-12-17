"""Inspect an immutable daily-price snapshot without repairing or trading it."""

from collections import Counter
import csv
from datetime import date, datetime
import hashlib
import io
import json
import math
from pathlib import Path


PRICE_COLUMNS = {"date", "open", "high", "low", "close", "volume"}
REVIEW_KEYS = ("historical_universe", "corporate_actions", "adjustments", "availability")


class Findings:
    def __init__(self):
        self.items = []
        self.counts = Counter()

    def add(self, severity, code, message, row=None):
        self.counts[f"{severity}:{code}"] += 1
        if len(self.items) < 100:
            item = {"severity": severity, "code": code, "message": message}
            if row is not None:
                item["row"] = row
            self.items.append(item)

    def status(self):
        if any(k.startswith("error:") for k in self.counts):
            return "FAIL"
        if any(k.startswith("blocker:") for k in self.counts):
            return "INCOMPLETE"
        return "PASS"


def sha256_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def _table(raw, findings, label):
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = reader.fieldnames or []
        if not header or len(set(header)) != len(header):
            findings.add("error", f"{label}_header", "Empty or duplicate CSV column names")
            return set(), []
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        findings.add("error", f"{label}_csv", f"Cannot parse UTF-8 CSV: {exc}")
        return set(), []
    for number, row in enumerate(rows, 2):
        if None in row or any(value is None for value in row.values()):
            findings.add("error", f"{label}_row_width", "CSV row does not match its header", number)
    return set(header), rows


def _date(value, findings, label, row):
    value = (value or "").strip()
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Use YYYY-MM-DD")
        return parsed
    except ValueError:
        findings.add("error", f"{label}_date", "Expected an ISO date YYYY-MM-DD", row)
        return None


def _number(value, name, findings, row):
    try:
        number = float(value)
        if not math.isfinite(number) or (number < 0 if name == "volume" else number <= 0):
            raise ValueError("Invalid numeric domain")
        return number
    except (TypeError, ValueError, OverflowError):
        findings.add("error", "invalid_number", f"Invalid finite {name}", row)
        return None


def _metadata(path, csv_hash, calendar_hash, findings):
    if path is None:
        findings.add("blocker", "metadata_missing", "Source and adjustment metadata are required")
        return {}
    try:
        metadata = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        findings.add("error", "metadata_invalid", f"Cannot read metadata: {exc}")
        return {}
    if (not isinstance(metadata, dict)
            or type(metadata.get("schema_version")) is not int
            or metadata["schema_version"] != 1):
        findings.add("error", "metadata_schema", "Expected a metadata object with schema_version 1")
        return {}
    for key in ("dataset_id", "source", "symbol", "currency", "venue", "calendar_source"):
        if not isinstance(metadata.get(key), str) or not metadata[key].strip():
            findings.add("blocker", "metadata_field", f"Missing nonempty metadata field: {key}")
    kind = metadata.get("data_kind")
    if not isinstance(kind, str) or kind not in {"market", "synthetic"}:
        findings.add("error", "data_kind", "data_kind must be market or synthetic")
    for key, actual in (("csv_sha256", csv_hash), ("calendar_sha256", calendar_hash)):
        expected = metadata.get(key)
        if actual is None:
            continue
        if not isinstance(expected, str) or len(expected) != 64:
            findings.add("blocker", "hash_missing", f"Missing SHA-256 declaration: {key}")
        elif expected != actual:
            findings.add("error", "hash_mismatch", f"Snapshot differs from metadata: {key}")
    price_basis = metadata.get("price_basis")
    if not isinstance(price_basis, str) or price_basis not in {"raw", "split_adjusted", "total_return_proxy"}:
        findings.add("blocker", "price_basis", "Declare the adjustment basis of all OHLC fields")
    volume_basis = metadata.get("volume_basis")
    if not isinstance(volume_basis, str) or volume_basis not in {"raw", "split_adjusted"}:
        findings.add("blocker", "volume_basis", "Declare raw or split-adjusted volume")
    if metadata.get("ohlc_same_basis") is not True:
        findings.add("blocker", "ohlc_basis", "A consistent OHLC adjustment basis must be documented")
    if isinstance(price_basis, str) and price_basis in {"split_adjusted", "total_return_proxy"}:
        notes = metadata.get("adjustment_notes")
        if not isinstance(notes, str) or not notes.strip():
            findings.add("blocker", "adjustment_notes", "Describe how OHLC adjustments were obtained")
    try:
        collected = datetime.fromisoformat(str(metadata.get("collected_at", "")).replace("Z", "+00:00"))
        if collected.utcoffset() is None:
            raise ValueError("Timezone is required")
    except ValueError:
        findings.add("blocker", "collection_time", "collected_at requires a timezone-aware ISO timestamp")
    reviews = metadata.get("reviews", {})
    if not isinstance(reviews, dict):
        reviews = {}
    for key in REVIEW_KEYS:
        review = reviews.get(key, {})
        if not isinstance(review, dict):
            review = {}
        state = review.get("status")
        if state == "not_applicable" and kind == "synthetic":
            continue
        if state == "documented":
            evidence = review.get("evidence")
            if isinstance(evidence, str) and evidence.strip():
                continue
        findings.add("blocker", "review_pending", f"Document the {key} review and its evidence")
    return metadata


def audit_prices(prices_path, *, start, as_of, metadata_path=None, calendar_path=None):
    """Return structural findings. PASS never certifies economic data or a strategy."""
    if type(start) is not date or type(as_of) is not date or start > as_of:
        raise ValueError("start and as_of must be ordered dates")
    raw = Path(prices_path).read_bytes()
    csv_hash = sha256_bytes(raw)
    findings = Findings()
    columns, rows = _table(raw, findings, "prices")
    missing_columns = sorted(PRICE_COLUMNS - columns)
    if missing_columns:
        findings.add("error", "missing_columns", "Required columns: " + ", ".join(missing_columns))
    if not rows:
        findings.add("error", "empty_prices", "The snapshot contains no price rows")
    observed = set()
    previous = None
    for number, row in enumerate(rows, 2):
        day = _date(row.get("date"), findings, "prices", number)
        if day is not None:
            if day in observed:
                findings.add("error", "duplicate_date", day.isoformat(), number)
            if previous is not None and day < previous:
                findings.add("error", "date_order", "Prices are not in chronological order", number)
            if not start <= day <= as_of:
                findings.add("error", "date_outside_scope", day.isoformat(), number)
            observed.add(day)
            previous = day
        values = {key: _number(row.get(key), key, findings, number)
                  for key in ("open", "high", "low", "close", "volume")}
        if all(values[key] is not None for key in ("open", "high", "low", "close")):
            if not (values["low"] <= min(values["open"], values["close"])
                    <= max(values["open"], values["close"]) <= values["high"]):
                findings.add("error", "ohlc_range", "OHLC prices have an impossible range", number)
        if values["volume"] == 0:
            findings.add("warning", "zero_volume", "Zero volume requires contextual review", number)
    expected = None
    calendar_hash = None
    if calendar_path is None:
        findings.add("blocker", "calendar_missing", "Provide an explicit reference-session calendar")
    else:
        calendar_raw = Path(calendar_path).read_bytes()
        calendar_hash = sha256_bytes(calendar_raw)
        calendar_columns, calendar_rows = _table(calendar_raw, findings, "calendar")
        if "date" not in calendar_columns:
            findings.add("error", "calendar_header", "The calendar requires a date column")
        expected = set()
        seen = set()
        previous_calendar = None
        for number, row in enumerate(calendar_rows, 2):
            day = _date(row.get("date"), findings, "calendar", number)
            if day is None:
                continue
            if day in seen:
                findings.add("error", "calendar_duplicate", day.isoformat(), number)
            if previous_calendar is not None and day < previous_calendar:
                findings.add("error", "calendar_order", "Reference sessions are not ordered", number)
            seen.add(day)
            previous_calendar = day
            if start <= day <= as_of:
                expected.add(day)
        if not expected:
            findings.add("error", "calendar_empty_scope", "No reference sessions in the declared window")
        missing = sorted(expected - observed)
        unexpected = sorted(observed - expected)
        if missing:
            findings.add("error", "missing_sessions", f"{len(missing)} missing: " + ", ".join(map(str, missing[:10])))
        if unexpected:
            findings.add("error", "unexpected_sessions", f"{len(unexpected)} unexpected: " + ", ".join(map(str, unexpected[:10])))
    metadata = _metadata(metadata_path, csv_hash, calendar_hash, findings)
    return {
        "schema_version": 1,
        "audit_kind": "daily_snapshot_structure_and_declared_provenance",
        "status": findings.status(),
        "scope": {"start": start.isoformat(), "as_of": as_of.isoformat()},
        "input": {"filename": Path(prices_path).name, "sha256": csv_hash,
                  "calendar_sha256": calendar_hash, "dataset_id": metadata.get("dataset_id"),
                  "data_kind": metadata.get("data_kind")},
        "statistics": {"price_rows": len(rows), "unique_dates": len(observed),
                       "expected_sessions": len(expected) if expected is not None else None,
                       "missing_sessions": len(expected - observed) if expected is not None else None,
                       "unexpected_sessions": len(observed - expected) if expected is not None else None},
        "issue_counts": dict(sorted(findings.counts.items())),
        "issues": findings.items,
        "issues_truncated": sum(findings.counts.values()) > len(findings.items),
        "economic_certification": False,
        "strategy_evaluation_performed": False,
        "limitations": ["Declared reviews and evidence are not independently certified",
                        "Reference-session calendar must be supplied and verified separately",
                        "No reconstruction of index membership, dividends or corporate actions",
                        "No price repair, download, backtest, model training or financial orders"],
    }
