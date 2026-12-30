from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

import pandas as pd

from features.fear_greed_features import build_fear_greed_feature
from store import TemporalRecord


class TestFearGreedFeatures(unittest.TestCase):
    def test_strict_as_of_alignment_and_contrarian_thresholds(self) -> None:
        t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
        candles = pd.DataFrame(
            {"date": [t0, t0 + timedelta(days=1), t0 + timedelta(days=2)]}
        )
        records = [
            TemporalRecord(
                source="fear_and_greed",
                symbol="CRYPTO_GLOBAL",
                ts=t0,
                available_at=t0 + timedelta(days=1),
                payload={"value": 15},
            ),
            TemporalRecord(
                source="fear_and_greed",
                symbol="CRYPTO_GLOBAL",
                ts=t0 + timedelta(days=1),
                available_at=t0 + timedelta(days=2),
                payload={"value": 82},
            ),
        ]
        sig = build_fear_greed_feature(candles, records)
        # Day 0 has no prior FNG -> 0.0; Day 1 sees Day 0 (15 -> +1.0); Day 2 sees 82 (-1.0)
        self.assertEqual(sig.tolist(), [0.0, 1.0, -1.0])
