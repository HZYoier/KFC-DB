"""Pure unit checks for member A's prediction script (no database required)."""

from __future__ import annotations

import argparse
import contextlib
import io
import math
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import train_predict as tp  # noqa: E402


class RawAndRoundingTests(unittest.TestCase):
    def test_negative_raw_is_not_clipped_and_prediction_is_nonnegative(self):
        self.assertEqual(tp.normalize_raw(-0.2), -0.2)
        self.assertEqual(tp.normalize_raw(-2.5), -2.5)
        self.assertEqual(tp.derived_quantities(-0.2), (0.0, 0))
        self.assertEqual(tp.derived_quantities(-2.5), (0.0, 0))

    def test_genuine_fraction_rounds_up_but_is_not_rounded_to_integer_raw(self):
        raw = tp.normalize_raw(1.2)
        self.assertEqual(raw, 1.2)
        self.assertEqual(tp.derived_quantities(raw), (1.2, 2))
        self.assertEqual(tp.derived_quantities(tp.normalize_raw(0.0001)), (0.0001, 1))

    def test_float_noise_near_integer_does_not_add_a_unit(self):
        for noisy, expected in ((1.000000008, 1.0), (5.000000041, 5.0), (5.0000004, 5.0),
                                (10000.0002, 10000.0), (0.0000000001, 0.0)):
            with self.subTest(noisy=noisy):
                raw = tp.normalize_raw(noisy)
                self.assertEqual(raw, expected)
                self.assertEqual(tp.derived_quantities(raw), (expected, int(expected)))

    def test_clear_fraction_above_integer_still_adds_a_unit(self):
        self.assertEqual(tp.normalize_raw(10000.002), 10000.002)
        self.assertEqual(tp.derived_quantities(10000.002), (10000.002, 10001))

    def test_negative_tiny_value_stays_negative_raw_but_zero_prediction(self):
        self.assertEqual(tp.normalize_raw(-0.000000001), -0.000000001)
        self.assertEqual(tp.derived_quantities(-0.000000001), (0.0, 0))

    def test_nonfinite_and_out_of_decimal_range_are_rejected(self):
        for bad in (math.inf, -math.inf, math.nan, 10_000_000_000.0):
            with self.subTest(bad=bad), self.assertRaises(tp.PredictionError):
                tp.normalize_raw(bad)


class TrainingOutputTests(unittest.TestCase):
    def test_constant_demand_noise_is_snapped_and_details_are_recorded(self):
        start = date(2026, 9, 19)
        rows = [tp.DailyRow(pid, start + timedelta(days=i), pid)
                for i in range(90) for pid in (1, 5)]
        result = tp.train_and_predict(rows, 20, start + timedelta(days=90), set())
        by_id = {p["product_id"]: p for p in result["results"]}
        self.assertEqual((by_id[1]["raw_qty"], by_id[1]["predicted_qty"], by_id[1]["rounded_qty"]),
                         (1.0, 1.0, 1))
        self.assertEqual((by_id[5]["raw_qty"], by_id[5]["predicted_qty"], by_id[5]["rounded_qty"]),
                         (5.0, 5.0, 5))
        for pid in (1, 5):
            self.assertEqual(by_id[pid]["model"], "LinearRegression")
            self.assertEqual(set(by_id[pid]["coefficients"]), set(tp.FEATURE_NAMES))
            evaluation = next(e for e in result["evaluation"] if e["product_id"] == pid)
            self.assertEqual((evaluation["train_rows"], evaluation["test_rows"]), (70, 20))
            samples = evaluation["test_predictions"]
            self.assertEqual(len(samples), 20)
            self.assertEqual(samples[0]["sale_date"], "2026-11-28")
            self.assertEqual(samples[-1]["sale_date"], "2026-12-17")
            self.assertTrue(all(sample["actual_qty"] == pid and sample["predicted_qty"] == float(pid)
                                for sample in samples))
            self.assertEqual(evaluation["coefficients"], by_id[pid]["coefficients"])

    def test_real_model_can_output_negative_raw_and_keeps_it(self):
        start = date(2026, 9, 1)
        quantities = [max(0, int(30 * math.sin(2 * math.pi * i / 7))) for i in range(60)]
        rows = [tp.DailyRow(1, start + timedelta(days=i), qty) for i, qty in enumerate(quantities)]
        result = tp.train_and_predict(rows, 5, start + timedelta(days=60), set())
        prediction = result["results"][0]
        evaluation = result["evaluation"][0]
        self.assertLess(prediction["raw_qty"], 0.0)
        self.assertEqual(prediction["predicted_qty"], 0.0)
        self.assertEqual(prediction["rounded_qty"], 0)
        self.assertEqual(len(evaluation["test_predictions"]), 5)
        self.assertTrue(any(sample["predicted_raw"] < 0 for sample in evaluation["test_predictions"]))
        self.assertTrue(all(sample["predicted_qty"] >= 0 for sample in evaluation["test_predictions"]))
        self.assertGreaterEqual(evaluation["mae"], 0.0)
        self.assertGreaterEqual(evaluation["rmse"], 0.0)

    def test_short_history_is_rejected(self):
        start = date(2026, 12, 1)
        rows = [tp.DailyRow(1, start + timedelta(days=i), 1) for i in range(3)]
        with self.assertRaisesRegex(tp.PredictionError, "至少需要 6 天"):
            tp.train_and_predict(rows, 20, start + timedelta(days=3), set())


class FailureLoggingTests(unittest.TestCase):
    def test_short_history_with_write_calls_failure_entry_once(self):
        start = date(2026, 12, 1)
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "short.csv"
            csv_path.write_text("product_id,sale_date,sold_qty\n" +
                                "".join(f"1,{start + timedelta(days=i)},1\n" for i in range(3)),
                                encoding="utf-8")
            captured = io.StringIO()
            with mock.patch.object(sys, "argv", ["train_predict.py", "--csv", str(csv_path),
                                                 "--write", "--dataset-version", "unit-short",
                                                 "--model-version", "u1"]), \
                    mock.patch.object(tp, "write_prediction") as writeback, \
                    contextlib.redirect_stdout(captured):
                rc = tp.main()
        self.assertEqual(rc, 1)
        writeback.assert_called_once()
        args, payload, results_json = writeback.call_args.args
        self.assertEqual(results_json, None)
        self.assertEqual(payload["results"], [])
        self.assertEqual(payload["dataset_version"], "unit-short")
        self.assertEqual(payload["prediction_date"], "2026-12-04")
        self.assertEqual(payload["train_start"], "2026-12-01")
        self.assertEqual(payload["train_end"], "2026-12-03")
        self.assertEqual(payload["model_version"], "u1")
        reason = writeback.call_args.kwargs["failure_reason"]
        self.assertIn("至少需要 6 天", reason)
        self.assertIn("ERROR:", captured.getvalue())

    def test_failure_before_rows_loaded_does_not_invent_metadata(self):
        captured = io.StringIO()
        with mock.patch.object(sys, "argv", ["train_predict.py", "--csv", "missing.csv", "--write"]), \
                mock.patch.object(tp, "write_prediction") as writeback, \
                contextlib.redirect_stdout(captured):
            rc = tp.main()
        self.assertEqual(rc, 1)
        writeback.assert_not_called()
        self.assertIn("未调用失败写回", captured.getvalue())

    def test_reason_is_sanitized_and_bounded(self):
        args = argparse.Namespace(password="s3cr3t-value")
        reason = tp.failure_reason_text(RuntimeError("dsn PWD=s3cr3t-value; " + "x" * 3000), args)
        self.assertNotIn("s3cr3t-value", reason)
        self.assertIn("PWD=***", reason)
        self.assertLessEqual(len(reason), 2048)


if __name__ == "__main__":
    unittest.main(verbosity=2)
