from __future__ import annotations

import unittest
from datetime import UTC, datetime

import pandas as pd

from features.time_features import compute_time_features, time_session_signal


class TestTimeFeatures(unittest.TestCase):
    def test_session_flags_and_signal(self) -> None:
        dates = pd.Series(
            [
                datetime(2026, 12, 28, 15, 0, tzinfo=UTC),  # Monday US session -> +1
                datetime(2026, 12, 28, 3, 0, tzinfo=UTC),   # Monday Asia session -> 0
                datetime(2026, 12, 27, 15, 0, tzinfo=UTC),  # Sunday weekend -> -1
            ]
        )
        feats = compute_time_features(dates)
        self.assertEqual(feats["is_us_session"].tolist(), [1.0, 0.0, 1.0])
        self.assertEqual(feats["is_weekend"].tolist(), [0.0, 0.0, 1.0])
        sig = time_session_signal(dates)
        self.assertEqual(sig.tolist(), [1.0, 0.0, -1.0])
