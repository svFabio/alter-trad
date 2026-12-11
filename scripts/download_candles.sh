#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/.venv/bin/python}"
FREQTRADE_BIN="${FREQTRADE_BIN:-$ROOT_DIR/.venv/bin/freqtrade}"
CONFIG_PATH="${CONFIG_PATH:-$ROOT_DIR/config/config_bybit_dryrun.json}"
DATA_DIR="${DATA_DIR:-$ROOT_DIR/user_data/data/bybit}"
TIMEFRAMES="${TIMEFRAMES:-5m 1h 1d}"
DAYS="${DAYS:-30}"
PAIRS="${PAIRS:-BTC/USDT ETH/USDT}"

if [[ ! -x "$FREQTRADE_BIN" ]]; then
  FREQTRADE_BIN="$PYTHON_BIN -m freqtrade"
fi

echo "Downloading Bybit spot OHLCV data (days=$DAYS, timeframes=$TIMEFRAMES, pairs=$PAIRS)..."
# shellcheck disable=SC2086
$FREQTRADE_BIN download-data \
  --config "$CONFIG_PATH" \
  --exchange bybit \
  --trading-mode spot \
  --timeframes $TIMEFRAMES \
  --days "$DAYS" \
  --pairs $PAIRS \
  --data-format-ohlcv feather

echo "Verifying downloaded OHLCV files..."
"$PYTHON_BIN" "$ROOT_DIR/scripts/verify_candles.py" --datadir "$DATA_DIR"
