"""MIT boundary checks on invented bars; no market downloads or portfolio runs."""
from copy import deepcopy
import csv
from datetime import date, timedelta
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from experiments import compare_vcp_reference as comparison
from mtf2.screen import Bar


ROOT = Path(__file__).resolve().parents[1]


class PinnedReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        spec = importlib.util.spec_from_file_location("invented_reference", ROOT/"examples/synthetic/generate_vcp.py")
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with patch("builtins.print"):
            module.generate(root)
        with (root/"sessions.csv").open() as f:
            self.sessions = [date.fromisoformat(r["date"]) for r in csv.DictReader(f)]
        self.histories = {s: [] for s in ("LEADER", "FLAT", "DECLINE")}
        with (root/"panel.csv").open() as f:
            for row in csv.DictReader(f):
                self.histories[row["symbol"]].append(Bar(date.fromisoformat(row["date"]),
                    *[float(row[k]) for k in ("open", "high", "low", "close", "volume")]))
        self.day = self.sessions[-1]

    def observe(self, symbol="LEADER", *, histories=None, sessions=None, observations=None):
        return comparison.observe_reference(histories or self.histories, sessions=sessions or self.sessions,
            observations=observations or [(self.day, symbol)])

    def test_license_notice_and_exact_upstream_git_blobs(self):
        vendor = comparison.VENDOR
        notice = (vendor/"LICENSE").read_text()
        self.assertIn("Copyright (c) 2026 TraderMonty", notice)
        self.assertIn("Permission is hereby granted", notice)
        manifest = json.loads((vendor/"UPSTREAM.json").read_text())
        self.assertEqual(manifest["license"], "MIT")
        self.assertTrue(manifest["upstream_files_unchanged"])
        for item in manifest["files"]:
            b = (vendor/item["local_path"]).read_bytes()
            self.assertEqual(hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest(), item["git_blob_sha"])

    def test_invented_three_contractions_have_manually_known_pivot(self):
        row = self.observe()[0]
        pattern = row["reference"]["pattern"]
        self.assertTrue(pattern["valid_vcp"])
        self.assertEqual(pattern["pivot_price"], 97)
        self.assertEqual(pattern["num_contractions"], 3)
        self.assertEqual(row["formation_as_of"], str(self.sessions[-2]))
        self.assertEqual(row["reference_window_sessions"], 120)

    def test_volume_window_and_formation_state_are_explicit(self):
        row = self.observe()[0]
        result = row["reference"]
        expected = round(880/964, 3)  # 10 prior bars excluding newest formation bar; 50-bar reference includes it
        self.assertEqual(result["volume"]["dry_up_ratio"], expected)
        self.assertEqual(result["volume"]["avg_volume_50d"], 964)
        self.assertEqual(result["execution_state_at_formation_close"]["state"], "Pre-breakout")

    def test_current_breakout_bar_cannot_rewrite_frozen_formation(self):
        before = self.observe()
        histories = deepcopy(self.histories)
        histories["LEADER"][-1] = Bar(self.day, 900, 1100, 850, 1000, 999999)
        self.assertEqual(before, self.observe(histories=histories))

    def test_appending_future_bars_does_not_change_past_observation(self):
        before = self.observe()
        days = self.sessions + [self.day+timedelta(days=3)]
        histories = deepcopy(self.histories)
        for symbol in histories:
            histories[symbol].append(Bar(days[-1], 1, 10000, 1, 9999, 999999))
        self.assertEqual(before, self.observe(histories=histories, sessions=days))

    def test_other_observation_dates_do_not_change_each_others_prefix(self):
        a = (self.sessions[-2], "LEADER")
        b = (self.sessions[-1], "LEADER")
        together = self.observe(observations=[a, b])
        self.assertEqual(together[0], self.observe(observations=[a])[0])
        self.assertEqual(together[1], self.observe(observations=[b])[0])

    def test_flat_series_is_not_manufactured_into_valid_pattern(self):
        row = self.observe("FLAT")[0]
        self.assertFalse(row["reference"]["pattern"]["valid_vcp"])
        self.assertEqual(row["reference"]["execution_state_at_formation_close"]["state"], "UNAVAILABLE")

    def test_no_import_aliases_leak_from_subprocess_to_trading_process(self):
        names = {k for k in sys.modules if k in ("_price_bars", "price_bar_utils") or k.startswith("calculators")}
        self.observe()
        self.assertEqual(names, {k for k in sys.modules if k in ("_price_bars", "price_bar_utils") or k.startswith("calculators")})

    def test_input_histories_and_calendar_remain_unchanged(self):
        before = deepcopy(self.histories), list(self.sessions)
        self.observe()
        self.assertEqual(before, (self.histories, self.sessions))

    def test_missing_prior_observation_is_not_filled_or_dropped(self):
        del self.histories["LEADER"][-3]
        with self.assertRaisesRegex(ValueError, "Missing observation"):
            self.observe()

    def test_duplicate_prior_date_is_rejected(self):
        self.histories["LEADER"].append(self.histories["LEADER"][-3])
        with self.assertRaises(ValueError):
            self.observe()

    def test_malformed_price_and_zero_volume_are_rejected(self):
        original = self.histories["LEADER"][-3]
        for bad in (Bar(original.session, 100, 90, 80, 95, 1000),
                    Bar(original.session, 95, 100, 90, 95, 0)):
            self.histories["LEADER"][-3] = bad
            with self.subTest(bar=bad), self.assertRaises(ValueError):
                self.observe()

    def test_insufficient_prior_ma_history_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "200 complete prior"):
            self.observe(observations=[(self.sessions[100], "LEADER")])

    def test_unordered_calendar_and_duplicate_observation_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Ordered unique"):
            self.observe(sessions=list(reversed(self.sessions)))
        key = (self.day, "LEADER")
        with self.assertRaisesRegex(ValueError, "Duplicate observation"):
            self.observe(observations=[key, key])

    def test_modified_vendor_file_is_rejected_before_execution(self):
        vendor = Path(self.tmp.name)/"vendor"
        shutil.copytree(comparison.VENDOR, vendor)
        with (vendor/"upstream/_price_bars.py").open("a") as f:
            f.write("\n# tampered invented test copy\n")
        with patch.object(comparison, "VENDOR", vendor), self.assertRaisesRegex(ValueError, "Changed pinned"):
            comparison.implementation_receipt()

    def test_unfrozen_experiment_is_rejected_before_any_scan(self):
        path = Path(self.tmp.name)/"experiment.json"
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, "Comparison freeze hash mismatch"):
            comparison.compare_frozen_files(path, expected_sha256="0"*64)


if __name__ == "__main__":
    unittest.main()
