"""Walk-forward research bench with 70/30 OOS split, costs, and multiple-testing correction."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from store import TemporalRecord


class ResearchIntegrityError(ValueError):
    """Raised when research data violates chronological or causal rules."""


@dataclass(frozen=True, slots=True)
class HorizonMetrics:
    """Evaluation metrics for a single sample segment and forward horizon."""

    segment: str  # "in_sample" | "out_of_sample" | "walk_forward"
    horizon_bars: int
    n_obs: int
    gross_return: float
    net_return: float
    sharpe: float
    max_drawdown: float
    win_rate: float
    turnover: float
    ic: float
    p_value: float
    adjusted_p_value: float | None = None


@dataclass(frozen=True, slots=True)
class ExperimentVerdict:
    """Final statistical verdict for a single alternative feature hypothesis."""

    feature_name: str
    verdict: str  # "APPROVED" | "REJECTED"
    reason: str
    in_sample: tuple[HorizonMetrics, ...]
    out_of_sample: tuple[HorizonMetrics, ...]
    walk_forward_sharpe_mean: float


def align_records_as_of(
    candles: pd.DataFrame,
    records: Sequence[TemporalRecord],
    *,
    value_key: str,
    candle_time_col: str = "date",
) -> pd.Series:
    """Align TemporalRecord values to candle times strictly with `available_at <= candle_time`."""
    if candle_time_col not in candles.columns:
        raise ResearchIntegrityError(f"Missing candle time column {candle_time_col!r}.")

    candle_times = pd.to_datetime(candles[candle_time_col], utc=True).dt.as_unit("us")
    if not candle_times.is_monotonic_increasing:
        raise ResearchIntegrityError("Candle timestamps must be sorted ascending.")

    if not records:
        return pd.Series(np.nan, index=candles.index, dtype=float)

    rows = []
    for rec in records:
        if rec.available_at < rec.ts:
            raise ResearchIntegrityError("TemporalRecord violates available_at >= ts.")
        raw_val = rec.payload.get(value_key)
        if raw_val is None:
            continue
        rows.append(
            {
                "available_at": pd.Timestamp(rec.available_at),
                "ts": pd.Timestamp(rec.ts),
                "val": float(raw_val),
            }
        )

    if not rows:
        return pd.Series(np.nan, index=candles.index, dtype=float)

    rec_df = (
        pd.DataFrame(rows)
        .sort_values(["available_at", "ts"], ascending=[True, True])
        .drop_duplicates(subset=["available_at"], keep="last")
        .reset_index(drop=True)
    )
    rec_df["available_at"] = pd.to_datetime(rec_df["available_at"], utc=True).dt.as_unit("us")
    left = pd.DataFrame({"candle_time": candle_times, "_orig_idx": candles.index}).sort_values(
        "candle_time"
    )
    merged = pd.merge_asof(
        left,
        rec_df[["available_at", "val"]],
        left_on="candle_time",
        right_on="available_at",
        direction="backward",
        allow_exact_matches=True,
    )
    aligned = pd.Series(merged["val"].to_numpy(dtype=float), index=merged["_orig_idx"])
    return aligned.reindex(candles.index)


def split_in_out_sample(
    df: pd.DataFrame,
    *,
    train_ratio: float = 0.70,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Chronologically split a dataset into 70% design (in-sample) and 30% untouched OOS."""
    if not 0.5 <= train_ratio <= 0.85:
        raise ValueError("train_ratio must be in [0.5, 0.85].")
    if len(df) < 20:
        raise ResearchIntegrityError("At least 20 observations are required for 70/30 split.")

    split_idx = int(len(df) * train_ratio)
    if split_idx < 10 or len(df) - split_idx < 10:
        raise ResearchIntegrityError("Both in-sample and out-of-sample segments need >= 10 rows.")
    return df.iloc[:split_idx].copy(), df.iloc[split_idx:].copy()


def holm_bonferroni_adjust(p_values: Sequence[float]) -> list[float]:
    """Adjust p-values for multiple hypothesis testing via Holm-Bonferroni step-down."""
    m = len(p_values)
    if m == 0:
        return []
    cleaned = [1.0 if math.isnan(p) else min(1.0, max(0.0, float(p))) for p in p_values]
    indexed = sorted(enumerate(cleaned), key=lambda pair: pair[1])
    adjusted = [1.0] * m
    running_max = 0.0
    for rank, (orig_idx, clean_p) in enumerate(indexed):
        scaled = (m - rank) * clean_p
        running_max = max(running_max, scaled)
        adjusted[orig_idx] = min(1.0, running_max)
    return adjusted


def _max_drawdown(returns: np.ndarray) -> float:
    if len(returns) == 0:
        return 0.0
    equity = np.cumprod(1.0 + returns)
    peaks = np.maximum.accumulate(equity)
    drawdowns = (equity - peaks) / peaks
    return float(abs(np.min(drawdowns)))


def _evaluate_segment_horizon(
    close: pd.Series,
    signal: pd.Series,
    *,
    segment: str,
    horizon_bars: int,
    fee_bps: float,
    slippage_bps: float,
    periods_per_year: float,
) -> HorizonMetrics:
    if horizon_bars < 1:
        raise ValueError("horizon_bars must be >= 1.")

    fwd_ret = close.shift(-horizon_bars) / close - 1.0
    frame = pd.DataFrame({"signal": signal, "fwd_ret": fwd_ret}).dropna()
    if len(frame) < 5:
        return HorizonMetrics(
            segment=segment,
            horizon_bars=horizon_bars,
            n_obs=len(frame),
            gross_return=0.0,
            net_return=0.0,
            sharpe=0.0,
            max_drawdown=0.0,
            win_rate=0.0,
            turnover=0.0,
            ic=0.0,
            p_value=1.0,
        )

    pos = np.sign(frame["signal"].to_numpy(dtype=float))
    # Non-overlapping sampled returns across `horizon_bars` prevent overlapping-bar inflation
    sampled_pos = pos[::horizon_bars]
    sampled_ret = frame["fwd_ret"].to_numpy(dtype=float)[::horizon_bars]

    if len(sampled_ret) < 3:
        return HorizonMetrics(
            segment=segment,
            horizon_bars=horizon_bars,
            n_obs=len(sampled_ret),
            gross_return=0.0,
            net_return=0.0,
            sharpe=0.0,
            max_drawdown=0.0,
            win_rate=0.0,
            turnover=0.0,
            ic=0.0,
            p_value=1.0,
        )

    prev_pos = np.concatenate(([0.0], sampled_pos[:-1]))
    delta_pos = np.abs(sampled_pos - prev_pos)
    cost_rate = (fee_bps + slippage_bps) / 10_000.0
    gross_strat = sampled_pos * sampled_ret
    net_strat = gross_strat - delta_pos * cost_rate

    std = float(np.std(net_strat, ddof=1)) if len(net_strat) > 1 else 0.0
    ann_factor = math.sqrt(max(1.0, periods_per_year / horizon_bars))
    sharpe = float((np.mean(net_strat) / std) * ann_factor) if std > 1e-12 else 0.0

    # Two-sided t-test against H0: mean net strategy return <= 0 (reported as two-sided p-value)
    if std > 1e-12:
        t_stat, two_sided_p = stats.ttest_1samp(net_strat, 0.0)
        p_val = float(two_sided_p) if float(t_stat) > 0 else 1.0
    else:
        p_val = 1.0

    if np.std(frame["signal"]) > 1e-12 and np.std(frame["fwd_ret"]) > 1e-12:
        ic_res = stats.spearmanr(frame["signal"], frame["fwd_ret"])
        ic_val = float(ic_res.statistic) if math.isfinite(float(ic_res.statistic)) else 0.0
    else:
        ic_val = 0.0

    active = net_strat[sampled_pos != 0]
    win_rate = float(np.mean(active > 0)) if len(active) > 0 else 0.0

    return HorizonMetrics(
        segment=segment,
        horizon_bars=horizon_bars,
        n_obs=len(sampled_ret),
        gross_return=float(np.prod(1.0 + gross_strat) - 1.0),
        net_return=float(np.prod(1.0 + net_strat) - 1.0),
        sharpe=sharpe,
        max_drawdown=_max_drawdown(net_strat),
        win_rate=win_rate,
        turnover=float(np.mean(delta_pos)),
        ic=ic_val,
        p_value=p_val,
    )


def walk_forward_sharpes(
    close: pd.Series,
    signal: pd.Series,
    *,
    n_folds: int = 3,
    horizon_bars: int = 1,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    periods_per_year: float = 24.0 * 365.0,
) -> list[float]:
    """Compute out-of-fold net Sharpe ratios across sequential walk-forward folds."""
    if n_folds < 2 or len(close) < n_folds * 12:
        return []
    fold_size = len(close) // (n_folds + 1)
    sharpes: list[float] = []
    for k in range(1, n_folds + 1):
        test_start = k * fold_size
        test_end = min(len(close), (k + 1) * fold_size)
        if test_end - test_start < 10:
            continue
        m = _evaluate_segment_horizon(
            close.iloc[test_start:test_end],
            signal.iloc[test_start:test_end],
            segment="walk_forward",
            horizon_bars=horizon_bars,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            periods_per_year=periods_per_year,
        )
        sharpes.append(m.sharpe)
    return sharpes


def evaluate_feature_hypothesis(
    *,
    feature_name: str,
    close: pd.Series,
    signal: pd.Series,
    horizons: Sequence[int] = (1, 4, 12),
    train_ratio: float = 0.70,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    periods_per_year: float = 24.0 * 365.0,
    alpha: float = 0.05,
    extra_tests_count: int = 0,
) -> ExperimentVerdict:
    """Evaluate one feature across multiple horizons using 70/30 OOS split + Holm correction."""
    if not feature_name.strip():
        raise ValueError("feature_name must be non-empty.")
    if len(close) != len(signal):
        raise ResearchIntegrityError("close and signal must have identical lengths.")

    df = pd.DataFrame(
        {"close": close.to_numpy(dtype=float), "signal": signal.to_numpy(dtype=float)}
    )
    in_df, out_df = split_in_out_sample(df, train_ratio=train_ratio)

    in_metrics = [
        _evaluate_segment_horizon(
            in_df["close"],
            in_df["signal"],
            segment="in_sample",
            horizon_bars=h,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            periods_per_year=periods_per_year,
        )
        for h in horizons
    ]
    out_raw = [
        _evaluate_segment_horizon(
            out_df["close"],
            out_df["signal"],
            segment="out_of_sample",
            horizon_bars=h,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            periods_per_year=periods_per_year,
        )
        for h in horizons
    ]

    p_pool = [m.p_value for m in out_raw] + [1.0] * max(0, extra_tests_count)
    adj_pool = holm_bonferroni_adjust(p_pool)
    out_metrics = [
        HorizonMetrics(
            segment=m.segment,
            horizon_bars=m.horizon_bars,
            n_obs=m.n_obs,
            gross_return=m.gross_return,
            net_return=m.net_return,
            sharpe=m.sharpe,
            max_drawdown=m.max_drawdown,
            win_rate=m.win_rate,
            turnover=m.turnover,
            ic=m.ic,
            p_value=m.p_value,
            adjusted_p_value=adj_pool[idx],
        )
        for idx, m in enumerate(out_raw)
    ]

    wf_sharpes = walk_forward_sharpes(
        in_df["close"],
        in_df["signal"],
        horizon_bars=horizons[0],
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        periods_per_year=periods_per_year,
    )
    wf_mean = float(np.mean(wf_sharpes)) if wf_sharpes else 0.0

    best_idx = max(range(len(out_metrics)), key=lambda i: out_metrics[i].sharpe)
    best_oos = out_metrics[best_idx]
    best_is = in_metrics[best_idx]

    approved = (
        best_is.sharpe > 0.0
        and best_oos.sharpe > 0.0
        and best_oos.net_return > 0.0
        and (best_oos.adjusted_p_value is not None and best_oos.adjusted_p_value < alpha)
    )
    if approved:
        reason = (
            f"OOS h={best_oos.horizon_bars} net_sharpe={best_oos.sharpe:.2f}, "
            f"adj_p={best_oos.adjusted_p_value:.4f} < {alpha}"
        )
        verdict = "APPROVED"
    else:
        reason = (
            f"Failed OOS/multiple-testing gate: best h={best_oos.horizon_bars} "
            f"IS_sharpe={best_is.sharpe:.2f}, OOS_sharpe={best_oos.sharpe:.2f}, "
            f"adj_p={best_oos.adjusted_p_value}"
        )
        verdict = "REJECTED"

    return ExperimentVerdict(
        feature_name=feature_name,
        verdict=verdict,
        reason=reason,
        in_sample=tuple(in_metrics),
        out_of_sample=tuple(out_metrics),
        walk_forward_sharpe_mean=wf_mean,
    )
