#!/usr/bin/env python3
"""Verify integrity of downloaded Freqtrade OHLCV candle files (feather/json)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


REQUIRED_COLUMNS = ("date", "open", "high", "low", "close", "volume")


@dataclass(frozen=True, slots=True)
class CandleFileReport:
    """Validation summary for one downloaded candle dataset."""

    path: Path
    rows: int
    first_ts: str
    last_ts: str


class CandleIntegrityError(ValueError):
    """Raised when a downloaded OHLCV dataset fails structural or temporal checks."""


def _load_candle_frame(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".feather":
        return pd.read_feather(path)
    if suffix == ".json":
        return pd.read_json(path)
    raise CandleIntegrityError(f"Unsupported candle file extension: {path}")


def verify_candle_file(path: Path) -> CandleFileReport:
    """Validate columns, non-emptiness, monotonic timestamps, and positive OHLC values."""
    if not path.is_file():
        raise CandleIntegrityError(f"Candle file does not exist: {path}")

    df = _load_candle_frame(path)
    if df.empty:
        raise CandleIntegrityError(f"Candle file is empty: {path}")

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        raise CandleIntegrityError(f"Candle file {path} missing columns: {missing_cols}")

    if df[list(REQUIRED_COLUMNS)].isna().any().any():
        raise CandleIntegrityError(f"Candle file {path} contains NaN values.")

    dates = pd.to_datetime(df["date"], utc=True)
    if not dates.is_monotonic_increasing or not dates.is_unique:
        raise CandleIntegrityError(f"Candle timestamps in {path} are not strictly increasing.")

    for col in ("open", "high", "low", "close"):
        if (df[col] <= 0).any():
            raise CandleIntegrityError(f"Non-positive {col!r} price found in {path}.")

    if (df["volume"] < 0).any():
        raise CandleIntegrityError(f"Negative volume found in {path}.")

    if (df["high"] < df["low"]).any():
        raise CandleIntegrityError(f"High < low anomaly found in {path}.")

    return CandleFileReport(
        path=path,
        rows=len(df),
        first_ts=dates.iloc[0].isoformat(),
        last_ts=dates.iloc[-1].isoformat(),
    )


def verify_directory(datadir: Path) -> list[CandleFileReport]:
    """Verify all `.feather` and `.json` OHLCV files under `datadir`."""
    if not datadir.exists():
        raise CandleIntegrityError(f"Data directory does not exist: {datadir}")

    candidates = sorted(
        p for p in datadir.rglob("*") if p.is_file() and p.suffix.lower() in {".feather", ".json"}
    )
    if not candidates:
        raise CandleIntegrityError(f"No candle files (.feather/.json) found in {datadir}")

    return [verify_candle_file(path) for path in candidates]


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for OHLCV dataset verification."""
    parser = argparse.ArgumentParser(description="Verify downloaded Freqtrade OHLCV candle files.")
    parser.add_argument(
        "--datadir",
        type=Path,
        default=Path("user_data/data/bybit"),
        help="Directory containing Bybit OHLCV files.",
    )
    args = parser.parse_args(argv)

    try:
        reports = verify_directory(args.datadir)
    except CandleIntegrityError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for rep in reports:
        print(f"OK {rep.path.name}: rows={rep.rows} range=[{rep.first_ts} .. {rep.last_ts}]")
    print(f"Verified {len(reports)} candle file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
