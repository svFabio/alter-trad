from __future__ import annotations

import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from research.evaluate_feature import run_smoke_check
from research.walk_forward import (
    align_records_as_of,
    evaluate_feature_hypothesis,
    holm_bonferroni_adjust,
    split_in_out_sample,
)
from store import TemporalRecord


class TestResearchBench(unittest.TestCase):
    def test_70_30_split_preserves_order_and_disjoint_sets(self) -> None:
        df = pd.DataFrame({"x": range(100)})
        in_df, out_df = split_in_out_sample(df, train_ratio=0.70)
        self.assertEqual(len(in_df), 70)
        self.assertEqual(len(out_df), 30)
        self.assertEqual(int(in_df["x"].iloc[-1]), 69)
        self.assertEqual(int(out_df["x"].iloc[0]), 70)

    def test_align_records_as_of_blocks_lookahead(self) -> None:
        t0 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
        candles = pd.DataFrame(
            {
                "date": pd.Series(
                    [t0, t0 + timedelta(hours=12), t0 + timedelta(days=1)],
                    dtype="datetime64[ms, UTC]",
                )
            }
        )
        records = [
            TemporalRecord(
                source="fear_and_greed",
                symbol="CRYPTO_GLOBAL",
                ts=t0,
                available_at=t0 + timedelta(days=1),
                payload={"value": 25},
            )
        ]
        aligned = align_records_as_of(candles, records, value_key="value")
        self.assertTrue(pd.isna(aligned.iloc[0]))
        self.assertTrue(pd.isna(aligned.iloc[1]))
        self.assertEqual(float(aligned.iloc[2]), 25.0)

    def test_holm_bonferroni_adjusts_multiple_tests(self) -> None:
        adj = holm_bonferroni_adjust([0.01, 0.04, 0.03])
        self.assertAlmostEqual(adj[0], 0.03)
        self.assertAlmostEqual(adj[2], 0.06)
        self.assertAlmostEqual(adj[1], 0.06)

    def test_costs_reduce_returns_and_strong_signal_passes_while_noise_fails(self) -> None:
        rng = np.random.default_rng(7)
        n = 500
        signal_arr = rng.choice([-1.0, 1.0], size=n)
        # Next-bar return positively driven by current signal
        ret = 0.004 * signal_arr + rng.normal(0.0, 0.002, size=n)
        close_vals = np.concatenate(([100.0], 100.0 * np.cumprod(1.0 + ret[:-1])))
        close = pd.Series(close_vals)
        signal = pd.Series(signal_arr)

        low_cost = evaluate_feature_hypothesis(
            feature_name="planted_edge",
            close=close,
            signal=signal,
            horizons=(1,),
            fee_bps=5.0,
            slippage_bps=2.0,
        )
        high_cost = evaluate_feature_hypothesis(
            feature_name="planted_edge_high_cost",
            close=close,
            signal=signal,
            horizons=(1,),
            fee_bps=50.0,
            slippage_bps=50.0,
        )
        self.assertEqual(low_cost.verdict, "APPROVED")
        self.assertLess(high_cost.out_of_sample[0].net_return, low_cost.out_of_sample[0].net_return)

        smoke = run_smoke_check()
        self.assertEqual(smoke.verdict, "REJECTED")

    def test_cli_smoke_entrypoint_runs(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "research.evaluate_feature", "--smoke"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("smoke_random_noise", proc.stdout)
