from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from scripts.verify_candles import CandleIntegrityError, verify_candle_file, verify_directory


class TestVerifyCandles(unittest.TestCase):
    def _write_feather(self, path: Path, df: pd.DataFrame) -> Path:
        df.to_feather(path)
        return path

    def test_valid_feather_passes_integrity_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
            df = pd.DataFrame(
                {
                    "date": [t0, t0 + timedelta(hours=1)],
                    "open": [100.0, 101.0],
                    "high": [102.0, 103.0],
                    "low": [99.0, 100.5],
                    "close": [101.0, 102.5],
                    "volume": [10.0, 12.5],
                }
            )
            fpath = self._write_feather(root / "BTC_USDT-1h.feather", df)
            reports = verify_directory(root)
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0].rows, 2)
            self.assertEqual(reports[0].path, fpath)

    def test_non_monotonic_or_invalid_candles_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
            bad_order = pd.DataFrame(
                {
                    "date": [t0 + timedelta(hours=1), t0],
                    "open": [100.0, 101.0],
                    "high": [102.0, 103.0],
                    "low": [99.0, 100.5],
                    "close": [101.0, 102.5],
                    "volume": [10.0, 12.5],
                }
            )
            fpath = self._write_feather(root / "bad.feather", bad_order)
            with self.assertRaises(CandleIntegrityError):
                verify_candle_file(fpath)

            bad_price = bad_order.copy()
            bad_price["date"] = [t0, t0 + timedelta(hours=1)]
            bad_price.loc[0, "close"] = -1.0
            self._write_feather(fpath, bad_price)
            with self.assertRaises(CandleIntegrityError):
                verify_candle_file(fpath)
