"""Pure feature transformations for GDELT historical news tone."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from research.walk_forward import align_records_as_of
from store import TemporalRecord


def gdelt_tone_momentum_signal(
    aligned_tone: pd.Series,
    *,
    fast_window: int = 4,
    slow_window: int = 24,
    min_spread: float = 0.25,
) -> pd.Series:
    """Directional signal from fast-vs-slow rolling mean of aligned GDELT average tone."""
    if fast_window < 1 or slow_window <= fast_window:
        raise ValueError("Require 1 <= fast_window < slow_window.")

    clean = aligned_tone.astype(float)
    fast = clean.rolling(window=fast_window, min_periods=fast_window).mean()
    slow = clean.rolling(window=slow_window, min_periods=slow_window).mean()
    spread = (fast - slow).to_numpy(dtype=float)

    signal = np.where(
        np.isnan(spread),
        0.0,
        np.where(spread >= min_spread, 1.0, np.where(spread <= -min_spread, -1.0, 0.0)),
    )
    return pd.Series(signal, index=aligned_tone.index, dtype=float)


def build_gdelt_feature(
    candles: pd.DataFrame,
    records: Sequence[TemporalRecord],
    *,
    candle_time_col: str = "date",
    fast_window: int = 4,
    slow_window: int = 24,
    min_spread: float = 0.25,
) -> pd.Series:
    """Align GDELT tone as-of `available_at <= candle_time` and compute momentum signal."""
    aligned = align_records_as_of(
        candles,
        records,
        value_key="avg_tone",
        candle_time_col=candle_time_col,
    )
    return gdelt_tone_momentum_signal(
        aligned,
        fast_window=fast_window,
        slow_window=slow_window,
        min_spread=min_spread,
    )
