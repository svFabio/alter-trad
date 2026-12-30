"""Collector for the Alternative.me Crypto Fear & Greed Index."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import requests

from store import TemporalRecord, TemporalStore


logger = logging.getLogger(__name__)

FNG_API_URL = "https://api.alternative.me/fng/"
DEFAULT_SOURCE = "fear_and_greed"
DEFAULT_SYMBOL = "CRYPTO_GLOBAL"


class FearAndGreedError(RuntimeError):
    """Raised when the Fear & Greed API returns an invalid or error response."""


@dataclass(frozen=True, slots=True)
class FearAndGreedConfig:
    """Configuration for the Fear & Greed collector."""

    url: str = FNG_API_URL
    source: str = DEFAULT_SOURCE
    symbol: str = DEFAULT_SYMBOL
    timeout_seconds: float = 15.0


def _conservative_available_at(ts_utc: datetime) -> datetime:
    """Return the start of the next UTC day (00:00:00 UTC) to prevent lookahead."""
    day_start = ts_utc.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return day_start + timedelta(days=1)


def parse_fng_payload(
    payload: Mapping[str, Any],
    *,
    captured_at: datetime | None = None,
    source: str = DEFAULT_SOURCE,
    symbol: str = DEFAULT_SYMBOL,
) -> list[TemporalRecord]:
    """Parse Alternative.me Fear & Greed JSON into TemporalRecord objects.

    Each daily point `ts` receives a conservative `available_at` equal to the
    following UTC midnight (`00:00:00 UTC`) so intraday candles on day D never
    peek at day D's finalized sentiment value.
    """
    if not isinstance(payload, Mapping):
        raise FearAndGreedError("Fear & Greed payload must be a JSON object.")

    metadata = payload.get("metadata")
    if isinstance(metadata, Mapping) and metadata.get("error"):
        raise FearAndGreedError(f"Fear & Greed API error: {metadata['error']}")

    raw_data = payload.get("data")
    if not isinstance(raw_data, list):
        raise FearAndGreedError("Fear & Greed payload missing 'data' list.")

    capture_dt = (captured_at or datetime.now(UTC)).astimezone(UTC)
    records: list[TemporalRecord] = []

    for item in raw_data:
        if not isinstance(item, Mapping):
            raise FearAndGreedError("Fear & Greed entry must be a JSON object.")
        if "timestamp" not in item or "value" not in item:
            raise FearAndGreedError("Fear & Greed entry missing required 'timestamp' or 'value'.")

        try:
            epoch_sec = int(item["timestamp"])
            index_value = int(item["value"])
            ts_utc = datetime.fromtimestamp(epoch_sec, tz=UTC)
        except (OverflowError, OSError, TypeError, ValueError) as exc:
            raise FearAndGreedError(
                f"Invalid Fear & Greed numeric/timestamp field: {item!r}"
            ) from exc

        if not 0 <= index_value <= 100:
            raise FearAndGreedError(f"Fear & Greed value out of [0, 100]: {index_value}")

        classification = str(item.get("value_classification") or "").strip() or "Unknown"
        available_at = _conservative_available_at(ts_utc)

        records.append(
            TemporalRecord(
                source=source,
                symbol=symbol,
                ts=ts_utc,
                available_at=available_at,
                captured_at=capture_dt,
                payload={
                    "value": index_value,
                    "value_classification": classification,
                },
            )
        )

    records.sort(key=lambda rec: rec.ts)
    return records


HttpGetFn = Callable[..., requests.Response]


def fetch_fear_and_greed(
    limit: int = 30,
    *,
    config: FearAndGreedConfig | None = None,
    http_get: HttpGetFn | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> list[TemporalRecord]:
    """Fetch Fear & Greed records from Alternative.me with conservative availability."""
    if limit < 0:
        raise ValueError("limit must be >= 0 (0 fetches full history on Alternative.me).")

    cfg = config or FearAndGreedConfig()
    getter = http_get or requests.get
    captured_at = (now_fn() if now_fn is not None else datetime.now(UTC)).astimezone(UTC)

    try:
        query_params: dict[str, str | int] = {"limit": limit, "format": "json"}
        response = getter(
            cfg.url,
            params=query_params,
            timeout=cfg.timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
    except FearAndGreedError:
        raise
    except (requests.RequestException, ValueError) as exc:
        raise FearAndGreedError(f"Failed fetching Fear & Greed API: {exc}") from exc

    return parse_fng_payload(
        data,
        captured_at=captured_at,
        source=cfg.source,
        symbol=cfg.symbol,
    )


def collect_fear_and_greed(
    store: TemporalStore,
    *,
    limit: int = 30,
    config: FearAndGreedConfig | None = None,
    http_get: HttpGetFn | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    """Fetch Fear & Greed records and store them idempotently into `store`."""
    records = fetch_fear_and_greed(
        limit=limit,
        config=config,
        http_get=http_get,
        now_fn=now_fn,
    )
    inserted = store.insert_many(records, on_duplicate="ignore")
    logger.info("Fear & Greed collected=%d inserted=%d", len(records), inserted)
    return inserted
