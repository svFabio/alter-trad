"""Pure UTC calendar and market-session feature transformations."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd


def compute_time_features(dates: pd.Series) -> pd.DataFrame:
    """Compute strictly causal UTC calendar and trading-session features from candle times."""
    dt_utc = pd.to_datetime(dates, utc=True)
    hour = dt_utc.dt.hour.to_numpy(dtype=float)
    dow = dt_utc.dt.day_of_week.to_numpy(dtype=float)

    hour_angle = 2.0 * math.pi * (hour / 24.0)
    is_us_session = ((hour >= 13.0) & (hour < 21.0)).astype(float)
    is_asia_session = ((hour >= 0.0) & (hour < 8.0)).astype(float)
    is_weekend = (dow >= 5.0).astype(float)

    return pd.DataFrame(
        {
            "hour_sin": np.sin(hour_angle),
            "hour_cos": np.cos(hour_angle),
            "is_us_session": is_us_session,
            "is_asia_session": is_asia_session,
            "is_weekend": is_weekend,
        },
        index=dates.index,
    )


def time_session_signal(dates: pd.Series) -> pd.Series:
    """Generate directional hypothesis signal (+1 US session, -1 weekend, 0 otherwise)."""
    feats = compute_time_features(dates)
    signal = np.where(
        feats["is_weekend"] > 0.5,
        -1.0,
        np.where(feats["is_us_session"] > 0.5, 1.0, 0.0),
    )
    return pd.Series(signal, index=dates.index, dtype=float)
