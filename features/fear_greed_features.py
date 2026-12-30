"""Pure feature transformations for Alternative.me Fear & Greed Index."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from research.walk_forward import align_records_as_of
from store import TemporalRecord


def fear_greed_contrarian_signal(
    aligned_fng: pd.Series,
    *,
    fear_threshold: float = 25.0,
    greed_threshold: float = 75.0,
) -> pd.Series:
    """Convert aligned FNG [0, 100] into contrarian signal (+1 extreme fear, -1 extreme greed)."""
    if fear_threshold >= greed_threshold:
        raise ValueError("fear_threshold must be < greed_threshold.")

    vals = aligned_fng.to_numpy(dtype=float)
    signal = np.where(
        np.isnan(vals),
        0.0,
        np.where(vals <= fear_threshold, 1.0, np.where(vals >= greed_threshold, -1.0, 0.0)),
    )
    return pd.Series(signal, index=aligned_fng.index, dtype=float)


def build_fear_greed_feature(
    candles: pd.DataFrame,
    records: Sequence[TemporalRecord],
    *,
    candle_time_col: str = "date",
    fear_threshold: float = 25.0,
    greed_threshold: float = 75.0,
) -> pd.Series:
    """Align Fear & Greed strictly as-of `available_at <= candle_time` and compute signal."""
    aligned = align_records_as_of(
        candles,
        records,
        value_key="value",
        candle_time_col=candle_time_col,
    )
    return fear_greed_contrarian_signal(
        aligned,
        fear_threshold=fear_threshold,
        greed_threshold=greed_threshold,
    )
