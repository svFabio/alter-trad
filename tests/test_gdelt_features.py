from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

import pandas as pd

from features.gdelt_features import build_gdelt_feature
from store import TemporalRecord


class TestGdeltFeatures(unittest.TestCase):
    def test_tone_momentum_signal_aligns_without_lookahead(self) -> None:
        t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
        candles = pd.DataFrame({"date": [t0 + timedelta(hours=i) for i in range(6)]})
        tones = [-1.0, -1.0, -1.0, -1.0, 1.5, 1.8]
        records = [
            TemporalRecord(
                source="gdelt_tone",
                symbol="CRYPTO_NEWS",
                ts=t0 + timedelta(hours=i) - timedelta(minutes=15),
                available_at=t0 + timedelta(hours=i),
                payload={"avg_tone": tones[i]},
            )
            for i in range(6)
        ]
        sig = build_gdelt_feature(candles, records, fast_window=2, slow_window=4, min_spread=0.2)
        self.assertEqual(float(sig.iloc[3]), 0.0)
        self.assertEqual(float(sig.iloc[5]), 1.0)
