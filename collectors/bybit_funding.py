"""Collector for Bybit perpetual funding rates via CCXT with pagination."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import ccxt

from store import TemporalRecord, TemporalStore


logger = logging.getLogger(__name__)

DEFAULT_SOURCE = "bybit_funding"
DEFAULT_SYMBOL = "BTC/USDT:USDT"
MAX_BYBIT_FUNDING_PAGE_LIMIT = 200


class BybitFundingError(RuntimeError):
    """Raised when fetching or parsing Bybit funding rates fails."""


class FundingExchangeClient(Protocol):
    """Minimal CCXT-compatible exchange interface for Bybit funding queries."""

    def fetch_funding_rate_history(
        self,
        symbol: str | None = None,
        since: int | None = None,
        limit: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]: ...

    def fetch_funding_rate(
        self,
        symbol: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class BybitFundingConfig:
    """Configuration for Bybit funding rate collection."""

    source: str = DEFAULT_SOURCE
    symbol: str = DEFAULT_SYMBOL
    page_limit: int = MAX_BYBIT_FUNDING_PAGE_LIMIT
    max_pages: int = 50


def build_bybit_public_client() -> FundingExchangeClient:
    """Create a read-only public CCXT Bybit swap client (no credentials needed)."""
    return ccxt.bybit({"enableRateLimit": True, "options": {"defaultType": "swap"}})


def _to_epoch_ms(dt: datetime) -> int:
    return int(dt.astimezone(UTC).timestamp() * 1000)


def _entry_to_record(
    entry: dict[str, Any],
    *,
    source: str,
    symbol: str,
    captured_at: datetime,
    is_live_snapshot: bool = False,
) -> TemporalRecord:
    raw_ts = entry.get("timestamp")
    raw_rate = entry.get("fundingRate")
    if raw_ts is None or raw_rate is None:
        raise BybitFundingError(f"Bybit funding entry missing timestamp or fundingRate: {entry!r}")

    try:
        ts_ms = int(raw_ts)
        rate = float(raw_rate)
    except (TypeError, ValueError) as exc:
        raise BybitFundingError(f"Invalid Bybit funding entry values: {entry!r}") from exc

    ts_utc = datetime.fromtimestamp(ts_ms / 1000.0, tz=UTC)
    # Settled historical funding rates are known at settlement timestamp `ts`.
    # Live/predicted snapshots may carry a future fundingTimestamp; clamp to >= ts.
    available_at = max(ts_utc, captured_at) if is_live_snapshot else ts_utc

    return TemporalRecord(
        source=source,
        symbol=symbol,
        ts=ts_utc,
        available_at=available_at,
        captured_at=captured_at,
        payload={
            "funding_rate": rate,
            "is_snapshot": is_live_snapshot,
        },
    )


def _process_funding_batch(
    batch: list[dict[str, Any]],
    *,
    since_ms: int | None,
    cursor_until_ms: int,
    source: str,
    symbol: str,
    captured_at: datetime,
    deduped: dict[int, TemporalRecord],
) -> int:
    """Validate and record a page of funding entries, returning the oldest timestamp in ms."""
    batch_timestamps: list[int] = []
    for item in batch:
        raw_ts = item.get("timestamp")
        if raw_ts is None:
            raise BybitFundingError(f"Missing timestamp in funding batch item: {item!r}")
        ts_ms = int(raw_ts)
        batch_timestamps.append(ts_ms)
        if since_ms is not None and ts_ms < since_ms:
            continue
        if ts_ms > cursor_until_ms:
            continue
        deduped[ts_ms] = _entry_to_record(
            item,
            source=source,
            symbol=symbol,
            captured_at=captured_at,
            is_live_snapshot=False,
        )
    return min(batch_timestamps)


def fetch_funding_history(
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    config: BybitFundingConfig | None = None,
    client: FundingExchangeClient | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> list[TemporalRecord]:
    """Fetch historical Bybit funding rates walking backward by page via `until`."""
    cfg = config or BybitFundingConfig()
    if not 1 <= cfg.page_limit <= MAX_BYBIT_FUNDING_PAGE_LIMIT:
        raise ValueError(f"page_limit must be in [1, {MAX_BYBIT_FUNDING_PAGE_LIMIT}].")
    if cfg.max_pages < 1:
        raise ValueError("max_pages must be >= 1.")

    now_utc = (now_fn() if now_fn is not None else datetime.now(UTC)).astimezone(UTC)
    since_ms = _to_epoch_ms(since) if since is not None else None
    cursor_until_ms = _to_epoch_ms(until) if until is not None else _to_epoch_ms(now_utc)
    if since_ms is not None and since_ms > cursor_until_ms:
        raise ValueError("since must be <= until.")

    exchange = client or build_bybit_public_client()
    deduped: dict[int, TemporalRecord] = {}

    for _ in range(cfg.max_pages):
        try:
            batch = exchange.fetch_funding_rate_history(
                cfg.symbol,
                since=None,
                limit=cfg.page_limit,
                params={"until": cursor_until_ms},
            )
        except Exception as exc:
            raise BybitFundingError(f"Bybit funding history fetch failed: {exc}") from exc

        if not batch:
            break

        oldest_ms = _process_funding_batch(
            batch,
            since_ms=since_ms,
            cursor_until_ms=cursor_until_ms,
            source=cfg.source,
            symbol=cfg.symbol,
            captured_at=now_utc,
            deduped=deduped,
        )
        if (since_ms is not None and oldest_ms <= since_ms) or len(batch) < cfg.page_limit:
            break
        if oldest_ms - 1 >= cursor_until_ms:
            break
        cursor_until_ms = oldest_ms - 1

    return [deduped[ts_ms] for ts_ms in sorted(deduped)]


def fetch_current_funding(
    *,
    config: BybitFundingConfig | None = None,
    client: FundingExchangeClient | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> TemporalRecord:
    """Fetch the current live Bybit funding rate snapshot with real `captured_at`."""
    cfg = config or BybitFundingConfig()
    now_utc = (now_fn() if now_fn is not None else datetime.now(UTC)).astimezone(UTC)
    exchange = client or build_bybit_public_client()
    try:
        snapshot = exchange.fetch_funding_rate(cfg.symbol)
    except Exception as exc:
        raise BybitFundingError(f"Bybit current funding fetch failed: {exc}") from exc

    if snapshot.get("timestamp") is None:
        snapshot = dict(snapshot)
        snapshot["timestamp"] = _to_epoch_ms(now_utc)

    return _entry_to_record(
        snapshot,
        source=cfg.source,
        symbol=cfg.symbol,
        captured_at=now_utc,
        is_live_snapshot=True,
    )


def collect_bybit_funding(
    store: TemporalStore,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    config: BybitFundingConfig | None = None,
    client: FundingExchangeClient | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    """Fetch paginated Bybit funding history and store idempotently in `store`."""
    records = fetch_funding_history(
        since=since,
        until=until,
        config=config,
        client=client,
        now_fn=now_fn,
    )
    inserted = store.insert_many(records, on_duplicate="ignore")
    logger.info("Bybit funding collected=%d inserted=%d", len(records), inserted)
    return inserted
