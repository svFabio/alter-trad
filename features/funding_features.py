"""Pure feature transformations for perpetual funding rates."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from research.walk_forward import align_records_as_of
from store import TemporalRecord


def funding_contrarian_signal(
    aligned_funding: pd.Series,
    *,
    z_window: int = 24,
    z_threshold: float = 1.0,
) -> pd.Series:
    """Contrarian signal from rolling z-score of settled funding rate."""
    if z_window < 3:
        raise ValueError("z_window must be >= 3.")
    if z_threshold <= 0:
        raise ValueError("z_threshold must be > 0.")

    clean = aligned_funding.astype(float)
    mean = clean.rolling(window=z_window, min_periods=z_window).mean()
    std = clean.rolling(window=z_window, min_periods=z_window).std(ddof=0)
    z_score = (clean - mean) / std.replace(0.0, np.nan)

    vals = z_score.to_numpy(dtype=float)
    signal = np.where(
        np.isnan(vals),
        0.0,
        np.where(vals >= z_threshold, -1.0, np.where(vals <= -z_threshold, 1.0, 0.0)),
    )
    return pd.Series(signal, index=aligned_funding.index, dtype=float)


def build_funding_feature(
    candles: pd.DataFrame,
    records: Sequence[TemporalRecord],
    *,
    candle_time_col: str = "date",
    z_window: int = 24,
    z_threshold: float = 1.0,
) -> pd.Series:
    """Align funding rates as-of `available_at <= candle_time` and compute contrarian signal."""
    aligned = align_records_as_of(
        candles,
        records,
        value_key="funding_rate",
        candle_time_col=candle_time_col,
    )
    return funding_contrarian_signal(aligned, z_window=z_window, z_threshold=z_threshold)
