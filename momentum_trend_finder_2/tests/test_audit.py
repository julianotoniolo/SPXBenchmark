"""Corruption and boundary tests using invented values, never market downloads."""

from datetime import date
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mtf2.audit import audit_prices


ROOT = Path(__file__).resolve().parents[1]
HEADER = "date,open,high,low,close,volume\n"
ROWS = ["2024-01-02,10,11,9,10.5,100\n",
        "2024-01-03,10.5,11.5,10,11,120\n",
        "2024-01-04,11,12,10.5,11.5,80\n"]


class SnapshotAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.prices = self.root / "prices.csv"
        self.calendar = self.root / "calendar.csv"
        self.metadata = self.root / "metadata.json"
        self.prices.write_text(HEADER + "".join(ROWS), encoding="utf-8")
        self.calendar.write_text("date\n2024-01-02\n2024-01-03\n2024-01-04\n", encoding="utf-8")
        self.meta = {
            "schema_version": 1, "dataset_id": "synthetic-test", "source": "invented fixture",
            "data_kind": "synthetic", "symbol": "DEMO", "currency": "USD", "venue": "SYNTHETIC",
            "calendar_source": "explicit invented session list", "price_basis": "raw",
            "volume_basis": "raw", "ohlc_same_basis": True,
            "collected_at": "2024-01-05T00:00:00+00:00",
            "reviews": {k: {"status": "not_applicable"} for k in
                        ("historical_universe", "corporate_actions", "adjustments", "availability")},
        }
        self.freeze_metadata()

    def freeze_metadata(self):
        self.meta["csv_sha256"] = hashlib.sha256(self.prices.read_bytes()).hexdigest()
        self.meta["calendar_sha256"] = hashlib.sha256(self.calendar.read_bytes()).hexdigest()
        self.metadata.write_text(json.dumps(self.meta), encoding="utf-8")

    def audit(self, **kwargs):
        params = {"start": date(2024, 1, 2), "as_of": date(2024, 1, 4),
                  "metadata_path": self.metadata, "calendar_path": self.calendar}
        params.update(kwargs)
        return audit_prices(self.prices, **params)

    def codes(self, report):
        return {item["code"] for item in report["issues"]}

    def test_valid_synthetic_snapshot_is_not_financial_certification(self):
        report = self.audit()
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["statistics"]["expected_sessions"], 3)
        self.assertFalse(report["economic_certification"])
        self.assertFalse(report["strategy_evaluation_performed"])

    def test_missing_provenance_and_calendar_remains_incomplete(self):
        report = self.audit(metadata_path=None, calendar_path=None)
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertTrue({"metadata_missing", "calendar_missing"} <= self.codes(report))

    def test_tampering_with_price_bytes_breaks_the_frozen_hash(self):
        self.prices.write_text(HEADER + "".join(ROWS).replace("120", "121"))
        self.assertIn("hash_mismatch", self.codes(self.audit()))
        self.assertEqual(self.audit()["status"], "FAIL")

    def test_tampering_with_reference_calendar_breaks_its_hash(self):
        self.calendar.write_text(self.calendar.read_text() + "2024-01-05\n")
        self.assertIn("hash_mismatch", self.codes(self.audit()))

    def test_missing_first_middle_or_last_session_is_reported(self):
        for missing in range(3):
            with self.subTest(missing=missing):
                self.prices.write_text(HEADER + "".join(row for i, row in enumerate(ROWS) if i != missing))
                self.freeze_metadata()
                report = self.audit()
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(report["statistics"]["missing_sessions"], 1)

    def test_future_bar_is_rejected_instead_of_silently_truncated(self):
        self.prices.write_text(HEADER + "".join(ROWS) + "2024-01-05,12,13,11,12,100\n")
        self.freeze_metadata()
        report = self.audit()
        self.assertIn("date_outside_scope", self.codes(report))
        self.assertIn("unexpected_sessions", self.codes(report))
        self.assertEqual(report["statistics"]["price_rows"], 4)

    def test_duplicate_date_is_not_deduplicated(self):
        self.prices.write_text(HEADER + ROWS[0] + "".join(ROWS))
        self.freeze_metadata()
        report = self.audit()
        self.assertIn("duplicate_date", self.codes(report))
        self.assertEqual(report["statistics"]["price_rows"], 4)

    def test_unsorted_snapshot_is_not_sorted_or_rewritten(self):
        self.prices.write_text(HEADER + "".join(reversed(ROWS)))
        self.freeze_metadata()
        original = self.prices.read_bytes()
        report = self.audit()
        self.assertIn("date_order", self.codes(report))
        self.assertEqual(self.prices.read_bytes(), original)

    def test_nonfinite_and_invalid_numeric_domains_are_rejected(self):
        for field, value in [(1, "0"), (1, "-1"), (2, "NaN"), (3, "Infinity"),
                             (4, "-Infinity"), (5, "-1"), (5, "NaN"), (4, "")]:
            with self.subTest(field=field, value=value):
                row = ROWS[0].strip().split(",")
                row[field] = value
                self.prices.write_text(HEADER + ",".join(row) + "\n" + "".join(ROWS[1:]))
                self.freeze_metadata()
                report = self.audit()
                self.assertEqual(report["status"], "FAIL")
                self.assertIn("invalid_number", self.codes(report))
                json.dumps(report, allow_nan=False)

    def test_impossible_ohlc_range_is_rejected(self):
        self.prices.write_text(HEADER + ROWS[0].replace(",11,9,", ",9,11,") + "".join(ROWS[1:]))
        self.freeze_metadata()
        self.assertIn("ohlc_range", self.codes(self.audit()))

    def test_zero_volume_is_a_warning_not_an_invented_trade(self):
        self.prices.write_text(HEADER + ROWS[0].replace(",100", ",0") + "".join(ROWS[1:]))
        self.freeze_metadata()
        report = self.audit()
        self.assertEqual(report["status"], "PASS")
        self.assertIn("zero_volume", self.codes(report))
        self.assertFalse(report["strategy_evaluation_performed"])

    def test_empty_snapshot_fails(self):
        self.prices.write_text(HEADER)
        self.freeze_metadata()
        self.assertIn("empty_prices", self.codes(self.audit()))

    def test_csv_schema_errors_are_reported(self):
        for content, expected in [("date,open,open\n2024-01-02,1,1\n", "prices_header"),
                                  ("date,open\n2024-01-02,1\n", "missing_columns"),
                                  (HEADER + ROWS[0].strip() + ",extra\n", "prices_row_width"),
                                  (HEADER + '"unterminated', "prices_csv")]:
            with self.subTest(expected=expected):
                self.prices.write_text(content)
                self.freeze_metadata()
                self.assertIn(expected, self.codes(self.audit()))

    def test_non_iso_date_is_rejected(self):
        self.prices.write_text(HEADER + ROWS[0].replace("2024-01-02", "20240102") + "".join(ROWS[1:]))
        self.freeze_metadata()
        self.assertIn("prices_date", self.codes(self.audit()))

    def test_explicit_calendar_does_not_assume_all_weekdays_are_sessions(self):
        self.prices.write_text(HEADER + ROWS[0] + ROWS[2])
        self.calendar.write_text("date\n2024-01-02\n2024-01-04\n")
        self.freeze_metadata()
        self.assertEqual(self.audit()["status"], "PASS")

    def test_invalid_calendar_is_not_accepted(self):
        for content, code in [("date\n2024-01-02\n2024-01-02\n", "calendar_duplicate"),
                              ("date\n2024-01-04\n2024-01-02\n", "calendar_order"),
                              ("date\n2023-01-01\n", "calendar_empty_scope"),
                              ("wrong\n2024-01-02\n", "calendar_header")]:
            with self.subTest(code=code):
                self.calendar.write_text(content)
                self.freeze_metadata()
                self.assertIn(code, self.codes(self.audit()))

    def test_unverified_market_reviews_keep_the_audit_incomplete(self):
        self.meta["data_kind"] = "market"
        self.freeze_metadata()
        self.assertEqual(self.audit()["status"], "INCOMPLETE")

    def test_documented_reviews_do_not_become_economic_certification(self):
        self.meta["data_kind"] = "market"
        for review in self.meta["reviews"].values():
            review.update(status="documented", evidence="An external review would be required")
        self.freeze_metadata()
        report = self.audit()
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["economic_certification"])

    def test_malformed_metadata_types_do_not_crash(self):
        for field, value in [("data_kind", []), ("price_basis", {}), ("volume_basis", []),
                             ("reviews", []), ("collected_at", "not-a-date"),
                             ("ohlc_same_basis", False), ("source", "")]:
            with self.subTest(field=field):
                original = self.meta[field]
                self.meta[field] = value
                self.freeze_metadata()
                self.assertNotEqual(self.audit()["status"], "PASS")
                self.meta[field] = original

    def test_wrong_metadata_root_and_boolean_version_are_rejected(self):
        for data in [[], {"schema_version": True}, {"schema_version": 2}]:
            self.metadata.write_text(json.dumps(data))
            self.assertIn("metadata_schema", self.codes(self.audit()))

    def test_adjusted_ohlc_requires_adjustment_notes(self):
        self.meta["price_basis"] = "total_return_proxy"
        self.freeze_metadata()
        self.assertIn("adjustment_notes", self.codes(self.audit()))

    def test_finding_sample_is_bounded_but_counts_are_complete(self):
        self.prices.write_text(HEADER + ROWS[0] * 150)
        self.freeze_metadata()
        report = self.audit()
        self.assertTrue(report["issues_truncated"])
        self.assertEqual(len(report["issues"]), 100)
        self.assertEqual(report["issue_counts"]["error:duplicate_date"], 149)

    def test_cli_serializes_the_report_and_exit_status(self):
        output = self.root / "reports" / "audit.json"
        command = [sys.executable, "-m", "mtf2", "audit-prices", str(self.prices),
                   "--start", "2024-01-02", "--as-of", "2024-01-04",
                   "--calendar", str(self.calendar), "--metadata", str(self.metadata),
                   "--output", str(output)]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(output.read_text())["status"], "PASS")
        self.prices.write_text(HEADER + ROWS[0])
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(output.read_text())["status"], "FAIL")

    def test_cli_refuses_to_overwrite_any_input(self):
        for source in (self.prices, self.calendar, self.metadata):
            with self.subTest(source=source.name):
                original = source.read_bytes()
                result = subprocess.run(
                    [sys.executable, "-m", "mtf2", "audit-prices", str(self.prices),
                     "--start", "2024-01-02", "--as-of", "2024-01-04",
                     "--calendar", str(self.calendar), "--metadata", str(self.metadata),
                     "--output", str(source)], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(source.read_bytes(), original)

    def test_cli_refuses_an_output_hardlinked_to_an_input(self):
        alias = self.root / "alias.csv"
        alias.hardlink_to(self.prices)
        original = self.prices.read_bytes()
        result = subprocess.run(
            [sys.executable, "-m", "mtf2", "audit-prices", str(self.prices),
             "--start", "2024-01-02", "--as-of", "2024-01-04",
             "--output", str(alias)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.prices.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
