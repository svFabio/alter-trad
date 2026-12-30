from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

import pandas as pd

from features.funding_features import build_funding_feature
from store import TemporalRecord


class TestFundingFeatures(unittest.TestCase):
    def test_contrarian_zscore_signal_fires_on_crowded_funding(self) -> None:
        t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
        candles = pd.DataFrame({"date": [t0 + timedelta(hours=i) for i in range(6)]})
        rates = [0.0001, 0.0001, 0.0001, 0.0001, 0.0005, -0.0004]
        records = [
            TemporalRecord(
                source="bybit_funding",
                symbol="BTC/USDT:USDT",
                ts=t0 + timedelta(hours=i),
                available_at=t0 + timedelta(hours=i),
                payload={"funding_rate": rates[i]},
            )
            for i in range(6)
        ]
        sig = build_funding_feature(candles, records, z_window=3, z_threshold=0.8)
        self.assertEqual(float(sig.iloc[4]), -1.0)
        self.assertEqual(float(sig.iloc[5]), 1.0)
