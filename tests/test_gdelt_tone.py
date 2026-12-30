from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from typing import Any

import requests

from collectors.gdelt_tone import (
    GdeltConfig,
    GdeltToneError,
    RateLimiter,
    collect_gdelt_tone,
    fetch_gdelt_tone,
    normalize_gdelt_query,
    parse_gdelt_timeline,
)
from store import TemporalStore


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class _FakeResponse:
    def __init__(self, data: Any, status_code: int = 200, text: str = "") -> None:
        self._data = data
        self.status_code = status_code
        self.text = text

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


class TestGdeltToneCollector(unittest.TestCase):
    def test_rate_limiter_enforces_5_second_interval(self) -> None:
        clock = _FakeClock()
        limiter = RateLimiter(5.0, clock=clock.monotonic, sleep_fn=clock.sleep)

        self.assertEqual(limiter.wait(), 0.0)
        clock.now += 1.5
        slept = limiter.wait()
        self.assertAlmostEqual(slept, 3.5)
        self.assertEqual(clock.sleeps, [3.5])

        clock.now += 6.0
        self.assertEqual(limiter.wait(), 0.0)

    def test_query_normalization_wraps_or_terms(self) -> None:
        self.assertEqual(normalize_gdelt_query("bitcoin OR crypto"), "(bitcoin OR crypto)")
        self.assertEqual(normalize_gdelt_query("(bitcoin OR crypto)"), "(bitcoin OR crypto)")
        with self.assertRaises(ValueError):
            normalize_gdelt_query("   ")

    def test_parse_timeline_sets_bucket_close_available_at_and_captured_at(self) -> None:
        payload = {
            "query_details": {"title": "(bitcoin OR cryptocurrency)", "date_resolution": "15m"},
            "timeline": [
                {
                    "series": "Average Tone",
                    "data": [
                        {"date": "20261227T171500Z", "value": -5.9459},
                        {"date": "20261227T170000Z", "value": -0.5654},
                    ],
                }
            ],
        }
        captured = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        recs = parse_gdelt_timeline(payload, captured_at=captured)

        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0].ts, datetime(2026, 12, 27, 17, 0, tzinfo=UTC))
        self.assertEqual(recs[0].available_at, datetime(2026, 12, 27, 17, 15, tzinfo=UTC))
        self.assertEqual(recs[0].captured_at, captured)
        self.assertAlmostEqual(recs[0].payload["avg_tone"], -0.5654)

    def test_collect_uses_rate_limiter_and_handles_text_errors(self) -> None:
        clock = _FakeClock()
        limiter = RateLimiter(5.0, clock=clock.monotonic, sleep_fn=clock.sleep)
        payload = {
            "query_details": {"date_resolution": "15m"},
            "timeline": [
                {"series": "Average Tone", "data": [{"date": "20261227T170000Z", "value": -1.2}]}
            ],
        }

        def ok_get(url: str, *, params: dict[str, str], timeout: float) -> _FakeResponse:
            return _FakeResponse(payload)

        with TemporalStore(":memory:") as store:
            cfg = GdeltConfig(query="bitcoin OR eth")
            n1 = collect_gdelt_tone(
                store,
                config=cfg,
                rate_limiter=limiter,
                http_get=ok_get,
                now_fn=lambda: datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
            )
            clock.now += 2.0
            n2 = collect_gdelt_tone(
                store,
                config=cfg,
                rate_limiter=limiter,
                http_get=ok_get,
                now_fn=lambda: datetime(2026, 12, 30, 12, 0, 5, tzinfo=UTC),
            )
            self.assertEqual(n1, 1)
            self.assertEqual(n2, 0)
            self.assertEqual(clock.sleeps, [3.0])

        def non_json_get(*_args: Any, **_kwargs: Any) -> _FakeResponse:
            return _FakeResponse(
                ValueError("invalid json"),
                text="Queries containing OR'd terms must be surrounded by ().",
            )

        with self.assertRaises(GdeltToneError) as ctx:
            fetch_gdelt_tone(rate_limiter=limiter, http_get=non_json_get)
        self.assertIn("Queries containing OR'd terms", str(ctx.exception))
        self.assertEqual(timedelta(minutes=15), timedelta(seconds=900))
