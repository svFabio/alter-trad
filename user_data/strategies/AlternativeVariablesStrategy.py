"""Freqtrade strategy integrating only Epic C validated alternative features (D-02)."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import talib.abstract as ta
from pandas import DataFrame

from freqtrade.strategy import IStrategy


_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from research.walk_forward import align_records_as_of  # noqa: E402
from store import TemporalStore  # noqa: E402


# Only features APPROVED in Epic C (70/30 OOS + Holm-Bonferroni) may be listed here.
# C-02..C-05 were all REJECTED on the 60d BTC/USDT evaluation, so this tuple stays empty
# until a future hypothesis passes out-of-sample validation.
VALIDATED_ALTERNATIVE_FEATURES: tuple[str, ...] = ()

_FEATURE_SOURCE_MAP: dict[str, tuple[str, str, str]] = {
    "fear_greed": ("fear_and_greed", "CRYPTO_GLOBAL", "value"),
    "funding_rate": ("bybit_funding", "BTC/USDT:USDT", "funding_rate"),
    "gdelt_tone": ("gdelt_tone", "CRYPTO_NEWS", "avg_tone"),
}


def merge_alternative_features(
    dataframe: DataFrame,
    store_path: str | Path | None = None,
    *,
    validated_features: Sequence[str] = VALIDATED_ALTERNATIVE_FEATURES,
) -> DataFrame:
    """Merge validated alternative data strictly using `available_at <= candle_open_time`."""
    df = dataframe.copy()
    if not validated_features or df.empty:
        return df

    if "date" not in df.columns:
        raise ValueError("Candle dataframe must include 'date' column for temporal alignment.")

    candle_times = pd.to_datetime(df["date"], utc=True)
    max_candle_time = candle_times.max().to_pydatetime()

    if store_path is None:
        return df

    db_file = Path(store_path)
    if not db_file.exists():
        return df

    with TemporalStore(db_file) as store:
        for feat_name in validated_features:
            if feat_name not in _FEATURE_SOURCE_MAP:
                raise ValueError(f"Unregistered alternative feature {feat_name!r}.")
            source, symbol, value_key = _FEATURE_SOURCE_MAP[feat_name]
            records = store.query_as_of(source, symbol, max_candle_time)
            df[f"alt_{feat_name}"] = align_records_as_of(
                df,
                records,
                value_key=value_key,
                candle_time_col="date",
            )
    return df


class AlternativeVariablesStrategy(IStrategy):
    """Strategy enforcing strict causal merge (`available_at <= candle_open_time`)."""

    INTERFACE_VERSION = 3
    can_short: bool = False

    timeframe = "1h"
    startup_candle_count: int = 50
    process_only_new_candles: bool = True

    minimal_roi = {
        "1440": 0.02,
        "720": 0.05,
        "0": 0.12,
    }
    stoploss = -0.08
    trailing_stop = False
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False

    # Configurable path to local TemporalStore SQLite; defaults to standard location.
    temporal_store_path: Path = Path("user_data/altertrad_store.sqlite")
    validated_features: tuple[str, ...] = VALIDATED_ALTERNATIVE_FEATURES

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        """Compute baseline indicators and strictly causal validated alternative features."""
        dataframe["ema_fast"] = ta.EMA(dataframe, timeperiod=12)
        dataframe["ema_slow"] = ta.EMA(dataframe, timeperiod=26)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        return merge_alternative_features(
            dataframe,
            self.temporal_store_path,
            validated_features=self.validated_features,
        )

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        """Enter long only on validated signal gate; defaults to baseline when none approved."""
        base_cond = (
            (dataframe["ema_fast"] > dataframe["ema_slow"])
            & (dataframe["rsi"] > 50.0)
            & (dataframe["rsi"] < 70.0)
            & (dataframe["volume"] > 0.0)
        )
        if "alt_fear_greed" in dataframe.columns:
            base_cond = base_cond & (dataframe["alt_fear_greed"].fillna(50.0) <= 35.0)
        dataframe.loc[base_cond, "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        """Exit long on trend reversal or overbought RSI."""
        dataframe.loc[
            (
                (dataframe["ema_fast"] < dataframe["ema_slow"])
                | (dataframe["rsi"] > 75.0)
            ),
            "exit_long",
        ] = 1
        return dataframe
