"""Small invented archives exercise data intake without replaying strategies."""

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from mtf2.archive import audit_gir_archive


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "GIR_Lab_Entry01_fixture/"
SECOND = "GIR_Lab_Entry02_fixture/"


def encoded_csv(columns, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


class ArchiveIntakeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "fixture.zip"

    def build(self, *, missing_member=False, mark_missing_ready=False, bad_price=False,
              duplicate=False, tamper_receipt=False, bad_calendar=False, prehistory_gap=False,
              missing_active_benchmark=False, include_ffty=False, zero_volume=False):
        dates = ["2024-01-01", "2024-01-02", "2024-01-03"] if prehistory_gap else ["2024-01-02", "2024-01-03"]
        data = {}
        put_json = lambda name, value: data.__setitem__(name, (json.dumps(value) + "\n").encode())
        put_json(PREFIX + "protocol.json", {"windows": {"full_10y": ["2024-01-02", "2024-01-03"]}})
        put_json(PREFIX + "data/evaluation_dates.json", dates + dates[:1] if bad_calendar else dates)
        members = {day: (["AAA"] if day < "2024-01-03" else ["AAA", "BBB"]) for day in dates}
        put_json(PREFIX + "data/membership.json", members)
        put_json(PREFIX + "data/terminal.json", {})
        eligibility = [{"date": d, "AAA": "True", "BBB": "True" if d == "2024-01-03" and
                        (not missing_member or mark_missing_ready) else "False"} for d in dates]
        data[PREFIX + "data/history_eligible.csv.gz"] = gzip.compress(encoded_csv(["date", "AAA", "BBB"], eligibility), mtime=0)
        prices = []
        for ticker in ["AAA", "BBB"]:
            for day in dates:
                missing = ticker == "BBB" and (day != "2024-01-03" or missing_member)
                row = {"date": day, "ticker": ticker, "basis": "adjusted_proxy",
                       "open": "" if missing else "10", "high": "" if missing else "11",
                       "low": "" if missing else "9", "close": "" if missing else "10.5",
                       "volume": "" if missing else "100"}
                if bad_price and ticker == "AAA" and day == "2024-01-02":
                    row["high"] = "8"
                prices.append(row)
        if duplicate:
            prices.append(prices[-1])
        data[PREFIX + "data/quotes.csv.gz"] = gzip.compress(encoded_csv(
            ["open", "high", "low", "close", "volume", "date", "ticker", "basis"], prices), mtime=0)
        for ticker in ["SPY", "QQQ", "SPMO"] + (["FFTY"] if include_ffty else []):
            rows = []
            for day in dates:
                missing = ticker == "SPMO" and ((prehistory_gap and day < "2024-01-02")
                                                or (missing_active_benchmark and day == "2024-01-02"))
                row = {"date": day, "open": "" if missing else "10", "high": "" if missing else "11",
                       "low": "" if missing else "9", "close": "" if missing else "10.5",
                       "volume": "" if missing else "0" if zero_volume else "100"}
                row.update({"adjusted_" + k: row[k] for k in ["open", "high", "low", "close"]})
                rows.append(row)
            data[PREFIX + f"data/benchmarks/{ticker}.csv"] = encoded_csv(
                ["date", "open", "high", "low", "close", "volume", "adjusted_open",
                 "adjusted_high", "adjusted_low", "adjusted_close"], rows)
        # These bytes must be hashed, never imported or executed by intake.
        data[PREFIX + "signals.py"] = b"raise AssertionError('Archived code must not execute')\n"
        data[SECOND + "reproduce.py"] = b"raise AssertionError('No replay is authorized')\n"
        frozen = {name[len(PREFIX):]: hashlib.sha256(raw).hexdigest()
                  for name, raw in data.items() if name.startswith(PREFIX) and not name.endswith(".py")}
        put_json(PREFIX + "protocol_freeze.json", {"frozen_before_results": True, "sha256": frozen})
        put_json(PREFIX + "implementation_freeze.json", {"frozen_before_results": True,
                 "sha256": {"signals.py": hashlib.sha256(data[PREFIX + "signals.py"]).hexdigest()}})
        put_json(SECOND + "implementation_freeze.json", {"reproduce.py": hashlib.sha256(data[SECOND + "reproduce.py"]).hexdigest()})
        if tamper_receipt:
            data[PREFIX + "data/benchmarks/SPY.csv"] += b"\n"
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, raw in data.items():
                archive.writestr(name, raw)
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def audit(self, **kwargs):
        digest = self.build(**kwargs)
        return audit_gir_archive(self.path, expected_sha256=digest)

    def codes(self, report):
        return {item["code"] for item in report["issues"]}

    def test_nonmember_missing_grid_rows_do_not_reduce_member_coverage(self):
        report = self.audit()
        self.assertEqual(report["member_coverage"]["expected_member_days"], 3)
        self.assertEqual(report["member_coverage"]["missing_ohlc_member_days"], 0)
        self.assertEqual(report["quotes"]["quality_counts"]["missing_all_ohlc"], 1)
        self.assertEqual(report["frozen_file_integrity_status"], "PASS")
        self.assertEqual(len(report["frozen_receipts"]), 3)
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertFalse(report["economic_certification"])
        self.assertFalse(report["strategy_evaluation_performed"])

    def test_missing_member_with_readiness_false_is_a_recorded_gap(self):
        report = self.audit(missing_member=True)
        self.assertEqual(report["member_coverage"]["missing_ohlc_member_days"], 1)
        self.assertEqual(report["member_coverage"]["ready_missing_price_points"], 0)
        self.assertIn("member_quote_gaps", self.codes(report))
        self.assertEqual(report["status"], "INCOMPLETE")

    def test_false_readiness_for_missing_price_fails(self):
        report = self.audit(missing_member=True, mark_missing_ready=True)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("eligible_price_missing", self.codes(report))

    def test_before_scope_benchmark_gaps_are_preserved_separately(self):
        report = self.audit(prehistory_gap=True)
        benchmark = report["benchmarks"]["SPMO"]
        self.assertEqual(benchmark["full_snapshot_audit"]["status"], "FAIL")
        self.assertEqual(benchmark["research_window_audit"]["statistics"]["price_rows"], 2)
        self.assertEqual(benchmark["missing_ohlc_rows_full_snapshot"], 1)
        self.assertNotIn("benchmark_structure", self.codes(report))
        self.assertIn("benchmark_prehistory_review", self.codes(report))
        self.assertEqual(report["status"], "INCOMPLETE")

    def test_a_benchmark_gap_inside_research_scope_fails(self):
        report = self.audit(missing_active_benchmark=True)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("benchmark_structure", self.codes(report))

    def test_changed_file_is_detected_even_when_the_zip_identity_is_pinned(self):
        report = self.audit(tamper_receipt=True)
        self.assertEqual(report["frozen_file_integrity_status"], "FAIL")
        self.assertIn("frozen_receipt_mismatch", self.codes(report))

    def test_wrong_archive_identity_stops_before_data_inspection(self):
        self.build()
        report = audit_gir_archive(self.path, expected_sha256="0" * 64)
        self.assertEqual(report["status"], "FAIL")
        self.assertNotIn("quotes", report)

    def test_invalid_prices_and_duplicate_quote_points_fail(self):
        for kwargs, code in [({"bad_price": True}, "invalid_quotes"), ({"duplicate": True}, "quote_index")]:
            with self.subTest(code=code):
                report = self.audit(**kwargs)
                self.assertEqual(report["status"], "FAIL")
                self.assertIn(code, self.codes(report))

    def test_duplicate_calendar_dates_are_rejected(self):
        digest = self.build(bad_calendar=True)
        with self.assertRaisesRegex(ValueError, "duplicate or unsorted"):
            audit_gir_archive(self.path, expected_sha256=digest)

    def test_ffty_omission_and_zero_volume_are_explicit(self):
        report = self.audit(zero_volume=True)
        self.assertEqual(report["benchmarks"]["FFTY"]["status"], "NOT_INCLUDED")
        self.assertIn("benchmark_zero_volume", self.codes(report))
        self.assertEqual(report["benchmarks"]["SPMO"]["research_zero_volume_rows"], 2)
        included = self.audit(include_ffty=True)
        self.assertNotIn("ffty_not_in_archive", self.codes(included))

    def test_intake_is_offline_and_preserves_archive_bytes(self):
        digest = self.build()
        original = self.path.read_bytes()
        with patch("socket.socket", side_effect=AssertionError("No network in an audit")):
            report = audit_gir_archive(self.path, expected_sha256=digest)
        self.assertFalse(report["strategy_evaluation_performed"])
        self.assertEqual(self.path.read_bytes(), original)

    def test_cli_audits_archive_and_refuses_to_overwrite_it(self):
        digest = self.build()
        output = self.path.parent / "report.json"
        command = [sys.executable, "-m", "mtf2", "audit-gir-archive", str(self.path),
                   "--expected-sha256", digest, "--output", str(output)]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(output.read_text())["status"], "INCOMPLETE")
        original = self.path.read_bytes()
        result = subprocess.run(command[:-1] + [str(self.path)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
