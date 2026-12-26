from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from store import TemporalRecord, TemporalStore
from user_data.strategies.AlternativeVariablesStrategy import (
    VALIDATED_ALTERNATIVE_FEATURES,
    AlternativeVariablesStrategy,
    merge_alternative_features,
)


class TestAlternativeVariablesStrategy(unittest.TestCase):
    def test_no_unvalidated_features_active_by_default(self) -> None:
        self.assertEqual(VALIDATED_ALTERNATIVE_FEATURES, ())

    def test_merge_alternative_features_blocks_lookahead(self) -> None:
        t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
        candles = pd.DataFrame(
            {
                "date": pd.Series(
                    [t0, t0 + timedelta(hours=12), t0 + timedelta(days=1)],
                    dtype="datetime64[ms, UTC]",
                ),
                "open": [100.0, 101.0, 102.0],
                "high": [101.0, 102.0, 103.0],
                "low": [99.0, 100.0, 101.0],
                "close": [100.5, 101.5, 102.5],
                "volume": [10.0, 11.0, 12.0],
            }
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite"
            with TemporalStore(db_path) as store:
                store.insert(
                    TemporalRecord(
                        source="fear_and_greed",
                        symbol="CRYPTO_GLOBAL",
                        ts=t0,
                        available_at=t0 + timedelta(days=1),
                        payload={"value": 20},
                    )
                )

            merged = merge_alternative_features(
                candles,
                db_path,
                validated_features=("fear_greed",),
            )
            self.assertTrue(pd.isna(merged["alt_fear_greed"].iloc[0]))
            self.assertTrue(pd.isna(merged["alt_fear_greed"].iloc[1]))
            self.assertEqual(float(merged["alt_fear_greed"].iloc[2]), 20.0)

    def test_strategy_populate_methods_run_cleanly(self) -> None:
        t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
        rows = 60
        candles = pd.DataFrame(
            {
                "date": [t0 + timedelta(hours=i) for i in range(rows)],
                "open": [100.0 + i * 0.2 for i in range(rows)],
                "high": [101.0 + i * 0.2 for i in range(rows)],
                "low": [99.0 + i * 0.2 for i in range(rows)],
                "close": [100.5 + i * 0.2 for i in range(rows)],
                "volume": [100.0] * rows,
            }
        )
        strat = AlternativeVariablesStrategy(config={})
        df = strat.populate_indicators(candles.copy(), {"pair": "BTC/USDT"})
        df = strat.populate_entry_trend(df, {"pair": "BTC/USDT"})
        df = strat.populate_exit_trend(df, {"pair": "BTC/USDT"})
        self.assertIn("ema_fast", df.columns)
        self.assertNotIn("alt_fear_greed", df.columns)
