from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from typing import Any

import requests

from collectors.fear_and_greed import (
    FearAndGreedError,
    collect_fear_and_greed,
    fetch_fear_and_greed,
    parse_fng_payload,
)
from store import TemporalStore


class _FakeResponse:
    def __init__(self, json_data: Any, status_code: int = 200) -> None:
        self._json_data = json_data
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data


class TestFearAndGreedCollector(unittest.TestCase):
    def test_conservative_next_day_available_at_prevents_lookahead(self) -> None:
        # 2026-12-29 00:00:00 UTC -> 1798502400
        # 2026-12-30 00:00:00 UTC -> 1798588800
        sample = {
            "name": "Fear and Greed Index",
            "data": [
                {"value": "10", "value_classification": "Extreme Fear", "timestamp": "1798588800"},
                {"value": "12", "value_classification": "Extreme Fear", "timestamp": "1798502400"},
            ],
            "metadata": {"error": None},
        }
        captured = datetime(2026, 12, 30, 16, 15, tzinfo=UTC)
        records = parse_fng_payload(sample, captured_at=captured)

        self.assertEqual(len(records), 2)
        # Sorted ascending by ts
        first, second = records
        self.assertEqual(first.ts, datetime(2026, 12, 29, 0, 0, tzinfo=UTC))
        self.assertEqual(first.available_at, datetime(2026, 12, 30, 0, 0, tzinfo=UTC))
        self.assertEqual(first.captured_at, captured)
        self.assertEqual(first.payload["value"], 12)

        self.assertEqual(second.ts, datetime(2026, 12, 30, 0, 0, tzinfo=UTC))
        self.assertEqual(second.available_at, datetime(2026, 12, 31, 0, 0, tzinfo=UTC))

        # Anti-lookahead check against TemporalStore
        with TemporalStore(":memory:") as store:
            inserted = store.insert_many(records, on_duplicate="raise")
            self.assertEqual(inserted, 2)

            # During 2026-12-29 intraday, 2026-12-29 F&G must NOT be visible
            intraday = datetime(2026, 12, 29, 23, 59, 59, tzinfo=UTC)
            self.assertEqual(store.query_as_of("fear_and_greed", "CRYPTO_GLOBAL", intraday), [])

            # At 2026-12-30 00:00:00 UTC, 2026-12-29 F&G becomes visible, NOT 2026-12-30
            next_day = datetime(2026, 12, 30, 0, 0, 0, tzinfo=UTC)
            visible = store.query_as_of("fear_and_greed", "CRYPTO_GLOBAL", next_day)
            self.assertEqual(len(visible), 1)
            self.assertEqual(visible[0].ts, first.ts)

    def test_collect_is_idempotent_with_mocked_http(self) -> None:
        sample = {
            "name": "Fear and Greed Index",
            "data": [
                {"value": "45", "value_classification": "Fear", "timestamp": "1798502400"},
            ],
            "metadata": {"error": None},
        }
        calls: list[dict[str, Any]] = []

        def fake_get(url: str, *, params: dict[str, Any], timeout: float) -> _FakeResponse:
            calls.append({"url": url, "params": params, "timeout": timeout})
            return _FakeResponse(sample)

        with TemporalStore(":memory:") as store:
            n1 = collect_fear_and_greed(
                store,
                limit=1,
                http_get=fake_get,
                now_fn=lambda: datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
            )
            n2 = collect_fear_and_greed(
                store,
                limit=1,
                http_get=fake_get,
                now_fn=lambda: datetime(2026, 12, 30, 13, 0, tzinfo=UTC),
            )
            self.assertEqual(n1, 1)
            self.assertEqual(n2, 0)
            self.assertEqual(store.count("fear_and_greed", "CRYPTO_GLOBAL"), 1)
            self.assertEqual(calls[0]["params"], {"limit": 1, "format": "json"})

    def test_errors_are_raised_cleanly(self) -> None:
        with self.assertRaises(FearAndGreedError):
            parse_fng_payload({"metadata": {"error": "rate limit"}, "data": []})

        with self.assertRaises(FearAndGreedError):
            parse_fng_payload({"data": [{"value": "150", "timestamp": "1798502400"}]})

        def failing_get(*_args: Any, **_kwargs: Any) -> _FakeResponse:
            return _FakeResponse({}, status_code=503)

        with self.assertRaises(FearAndGreedError):
            fetch_fear_and_greed(limit=5, http_get=failing_get)

        def bad_json_get(*_args: Any, **_kwargs: Any) -> _FakeResponse:
            return _FakeResponse(ValueError("malformed json"))

        with self.assertRaises(FearAndGreedError):
            fetch_fear_and_greed(limit=5, http_get=bad_json_get)

        with self.assertRaises(FearAndGreedError):
            parse_fng_payload({"data": [{"value": "50", "timestamp": "999999999999999"}]})

        with self.assertRaises(ValueError):
            fetch_fear_and_greed(limit=-1)

    def test_intraday_timestamp_still_maps_to_next_utc_midnight(self) -> None:
        ts = int(datetime(2026, 12, 29, 14, 30, tzinfo=UTC).timestamp())
        recs = parse_fng_payload(
            {"data": [{"value": "55", "value_classification": "Neutral", "timestamp": str(ts)}]}
        )
        self.assertEqual(
            recs[0].available_at,
            datetime(2026, 12, 30, 0, 0, tzinfo=UTC),
        )
        self.assertGreater(recs[0].available_at - recs[0].ts, timedelta(0))
