from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from typing import Any

from collectors.bybit_funding import (
    BybitFundingConfig,
    BybitFundingError,
    collect_bybit_funding,
    fetch_current_funding,
    fetch_funding_history,
)
from store import TemporalStore


class _FakeBybitClient:
    def __init__(self, entries: list[dict[str, Any]], *, fail: bool = False) -> None:
        self._entries = sorted(entries, key=lambda item: int(item["timestamp"]))
        self._fail = fail
        self.calls: list[dict[str, Any]] = []

    def fetch_funding_rate_history(
        self,
        symbol: str | None = None,
        since: int | None = None,
        limit: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if self._fail:
            raise RuntimeError("network error")
        self.calls.append({"symbol": symbol, "since": since, "limit": limit, "params": params})
        until_ms = int((params or {}).get("until", 10**15))
        page_size = int(limit or 200)
        eligible = [e for e in self._entries if int(e["timestamp"]) <= until_ms]
        return eligible[-page_size:]

    def fetch_funding_rate(
        self,
        symbol: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._fail:
            raise RuntimeError("network error")
        return {
            "symbol": symbol,
            "fundingRate": 0.00012,
            "timestamp": int(datetime(2026, 12, 30, 12, 0, tzinfo=UTC).timestamp() * 1000),
        }


class TestBybitFundingCollector(unittest.TestCase):
    def test_backward_pagination_and_since_filtering(self) -> None:
        base = datetime(2026, 12, 29, 0, 0, tzinfo=UTC)
        entries = [
            {
                "symbol": "BTC/USDT:USDT",
                "fundingRate": 0.0001 * (i + 1),
                "timestamp": int((base + timedelta(hours=8 * i)).timestamp() * 1000),
            }
            for i in range(5)
        ]
        client = _FakeBybitClient(entries)
        cfg = BybitFundingConfig(page_limit=2, max_pages=10)

        since = base + timedelta(hours=8)
        until = base + timedelta(hours=32)

        records = fetch_funding_history(
            since=since,
            until=until,
            config=cfg,
            client=client,
            now_fn=lambda: datetime(2026, 12, 30, 16, 0, tzinfo=UTC),
        )

        # Should include i=1,2,3,4 (4 records), paginated across multiple calls
        self.assertGreaterEqual(len(client.calls), 2)
        self.assertEqual(
            [r.ts for r in records],
            [base + timedelta(hours=8 * i) for i in range(1, 5)],
        )
        for rec in records:
            self.assertEqual(rec.available_at, rec.ts)

        with TemporalStore(":memory:") as store:
            inserted = collect_bybit_funding(
                store,
                since=since,
                until=until,
                config=cfg,
                client=client,
                now_fn=lambda: datetime(2026, 12, 30, 16, 0, tzinfo=UTC),
            )
            self.assertEqual(inserted, 4)
            # Re-collecting ignores duplicates cleanly
            self.assertEqual(
                collect_bybit_funding(store, since=since, until=until, config=cfg, client=client),
                0,
            )

    def test_current_funding_snapshot_enforces_causal_availability(self) -> None:
        client = _FakeBybitClient([])
        captured = datetime(2026, 12, 30, 12, 5, tzinfo=UTC)
        rec = fetch_current_funding(client=client, now_fn=lambda: captured)
        self.assertEqual(rec.ts, datetime(2026, 12, 30, 12, 0, tzinfo=UTC))
        self.assertEqual(rec.available_at, captured)
        self.assertGreaterEqual(rec.available_at, rec.ts)
        self.assertTrue(rec.payload["is_snapshot"])

    def test_error_handling_and_validation(self) -> None:
        client = _FakeBybitClient([], fail=True)
        with self.assertRaises(BybitFundingError):
            fetch_funding_history(client=client)
        with self.assertRaises(BybitFundingError):
            fetch_current_funding(client=client)

        with self.assertRaises(ValueError):
            fetch_funding_history(
                config=BybitFundingConfig(page_limit=500),
                client=_FakeBybitClient([]),
            )
        with self.assertRaises(ValueError):
            fetch_funding_history(
                since=datetime(2026, 12, 30, tzinfo=UTC),
                until=datetime(2026, 12, 29, tzinfo=UTC),
                client=_FakeBybitClient([]),
            )
