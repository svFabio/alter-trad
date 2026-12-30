"""Collector for GDELT DOC 2.0 news tone timeline with strict 5s rate limiting."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import requests

from store import TemporalRecord, TemporalStore


logger = logging.getLogger(__name__)

GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
DEFAULT_SOURCE = "gdelt_tone"
DEFAULT_SYMBOL = "CRYPTO_NEWS"
DEFAULT_QUERY = "(bitcoin OR cryptocurrency)"
MIN_REQUEST_INTERVAL_SECONDS = 5.0
_RESOLUTION_RE = re.compile(r"^(\d+)([mhd])$")


class GdeltToneError(RuntimeError):
    """Raised when the GDELT DOC 2.0 API fails or returns invalid data."""


@dataclass(frozen=True, slots=True)
class GdeltConfig:
    """Configuration for GDELT news tone collection."""

    url: str = GDELT_DOC_URL
    source: str = DEFAULT_SOURCE
    symbol: str = DEFAULT_SYMBOL
    query: str = DEFAULT_QUERY
    timespan: str = "7d"
    min_interval_seconds: float = MIN_REQUEST_INTERVAL_SECONDS
    timeout_seconds: float = 20.0


class RateLimiter:
    """Blocking rate limiter guaranteeing at least `min_interval` seconds between calls."""

    def __init__(
        self,
        min_interval: float = MIN_REQUEST_INTERVAL_SECONDS,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if min_interval < 0:
            raise ValueError("min_interval must be >= 0.")
        self._min_interval = float(min_interval)
        self._clock = clock
        self._sleep_fn = sleep_fn
        self._last_call: float | None = None

    def wait(self) -> float:
        """Sleep if needed so `min_interval` elapsed since last call; returns slept seconds."""
        now = self._clock()
        slept = 0.0
        if self._last_call is not None:
            elapsed = now - self._last_call
            remaining = self._min_interval - elapsed
            if remaining > 0:
                self._sleep_fn(remaining)
                slept = remaining
                now = self._clock()
        self._last_call = now
        return slept


def normalize_gdelt_query(query: str) -> str:
    """Ensure OR queries are wrapped in parentheses as required by GDELT DOC 2.0."""
    stripped = query.strip()
    if not stripped:
        raise ValueError("GDELT query must not be empty.")
    if " OR " in stripped and not (stripped.startswith("(") and stripped.endswith(")")):
        return f"({stripped})"
    return stripped


def _parse_resolution(raw_resolution: str) -> timedelta:
    match = _RESOLUTION_RE.match(raw_resolution.strip().lower())
    if not match:
        return timedelta(minutes=15)
    amount = int(match.group(1))
    unit = match.group(2)
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    return timedelta(days=amount)


def _parse_gdelt_timestamp(raw_date: str) -> datetime:
    cleaned = raw_date.strip()
    try:
        return datetime.strptime(cleaned, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise GdeltToneError(f"Unsupported GDELT timestamp format: {raw_date!r}") from exc


def parse_gdelt_timeline(
    payload: Mapping[str, Any],
    *,
    captured_at: datetime | None = None,
    source: str = DEFAULT_SOURCE,
    symbol: str = DEFAULT_SYMBOL,
    query: str = DEFAULT_QUERY,
) -> list[TemporalRecord]:
    """Parse GDELT `timelinetone` JSON payload into TemporalRecord items."""
    if not isinstance(payload, Mapping):
        raise GdeltToneError("GDELT payload must be a JSON object.")

    details = payload.get("query_details")
    resolution_raw = (
        str(details.get("date_resolution", "15m"))
        if isinstance(details, Mapping)
        else "15m"
    )
    bucket_delta = _parse_resolution(resolution_raw)

    timeline = payload.get("timeline")
    if not isinstance(timeline, list) or not timeline:
        raise GdeltToneError("GDELT payload missing non-empty 'timeline' list.")

    capture_dt = (captured_at or datetime.now(UTC)).astimezone(UTC)
    records: list[TemporalRecord] = []

    first_series = timeline[0]
    if not isinstance(first_series, Mapping) or not isinstance(first_series.get("data"), list):
        raise GdeltToneError("GDELT timeline series missing 'data' list.")

    for point in first_series["data"]:
        if not isinstance(point, Mapping):
            raise GdeltToneError("GDELT data point must be a JSON object.")
        if "date" not in point or "value" not in point:
            raise GdeltToneError(f"GDELT point missing 'date' or 'value': {point!r}")

        ts_utc = _parse_gdelt_timestamp(str(point["date"]))
        try:
            tone_value = float(point["value"])
        except (TypeError, ValueError) as exc:
            raise GdeltToneError(f"Invalid GDELT tone value: {point!r}") from exc

        # Bucket starting at `ts_utc` cannot be fully known until the bucket closes.
        available_at = ts_utc + bucket_delta

        records.append(
            TemporalRecord(
                source=source,
                symbol=symbol,
                ts=ts_utc,
                available_at=available_at,
                captured_at=capture_dt,
                payload={
                    "avg_tone": tone_value,
                    "resolution": resolution_raw,
                    "query": query,
                },
            )
        )

    records.sort(key=lambda rec: rec.ts)
    return records


HttpGetFn = Callable[..., requests.Response]


def fetch_gdelt_tone(
    *,
    config: GdeltConfig | None = None,
    rate_limiter: RateLimiter | None = None,
    http_get: HttpGetFn | None = None,
    now_fn: Callable[[], datetime] | None = None,
    start_dt: datetime | None = None,
    end_dt: datetime | None = None,
) -> list[TemporalRecord]:
    """Fetch GDELT `timelinetone` enforcing 1 request per 5 seconds and storing `captured_at`."""
    cfg = config or GdeltConfig()
    limiter = rate_limiter or RateLimiter(cfg.min_interval_seconds)
    getter = http_get or requests.get
    norm_query = normalize_gdelt_query(cfg.query)

    params: dict[str, str] = {
        "query": norm_query,
        "mode": "timelinetone",
        "format": "json",
    }
    if start_dt is not None and end_dt is not None:
        params["STARTDATETIME"] = start_dt.astimezone(UTC).strftime("%Y%m%d%H%M%S")
        params["ENDDATETIME"] = end_dt.astimezone(UTC).strftime("%Y%m%d%H%M%S")
    else:
        params["TIMESPAN"] = cfg.timespan

    limiter.wait()
    captured_at = (now_fn() if now_fn is not None else datetime.now(UTC)).astimezone(UTC)

    try:
        response = getter(cfg.url, params=params, timeout=cfg.timeout_seconds)
        response.raise_for_status()
        data = response.json()
    except GdeltToneError:
        raise
    except (requests.RequestException, ValueError) as exc:
        body_preview = ""
        if "response" in locals() and hasattr(response, "text"):
            body_preview = f" ({response.text[:160]})"
        raise GdeltToneError(f"GDELT fetch failed: {exc}{body_preview}") from exc

    return parse_gdelt_timeline(
        data,
        captured_at=captured_at,
        source=cfg.source,
        symbol=cfg.symbol,
        query=norm_query,
    )


def collect_gdelt_tone(
    store: TemporalStore,
    *,
    config: GdeltConfig | None = None,
    rate_limiter: RateLimiter | None = None,
    http_get: HttpGetFn | None = None,
    now_fn: Callable[[], datetime] | None = None,
    start_dt: datetime | None = None,
    end_dt: datetime | None = None,
) -> int:
    """Fetch GDELT tone series and insert idempotently into `store`."""
    records = fetch_gdelt_tone(
        config=config,
        rate_limiter=rate_limiter,
        http_get=http_get,
        now_fn=now_fn,
        start_dt=start_dt,
        end_dt=end_dt,
    )
    inserted = store.insert_many(records, on_duplicate="ignore")
    logger.info("GDELT tone collected=%d inserted=%d", len(records), inserted)
    return inserted
