from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from collectors.bybit_funding import BybitFundingConfig, collect_bybit_funding
from collectors.fear_and_greed import collect_fear_and_greed
from collectors.gdelt_tone import RateLimiter, collect_gdelt_tone
from collectors.reddit_collector import RedditClient, RedditConfig, collect_reddit_posts
from store import TemporalStore


FIXTURES_DIR = Path(__file__).parent / "fixtures"


class _JsonResponse:
    def __init__(self, payload: Any, headers: dict[str, str] | None = None) -> None:
        self._payload = payload
        self.headers = headers or {}
        self.status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> Any:
        return self._payload


class _OfflineBybit:
    def fetch_funding_rate_history(
        self,
        symbol: str | None = None,
        since: int | None = None,
        limit: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        return [
            {
                "symbol": symbol,
                "fundingRate": 0.00005,
                "timestamp": int(datetime(2026, 12, 29, 8, 0, tzinfo=UTC).timestamp() * 1000),
            },
            {
                "symbol": symbol,
                "fundingRate": 0.00008,
                "timestamp": int(datetime(2026, 12, 29, 16, 0, tzinfo=UTC).timestamp() * 1000),
            },
        ]

    def fetch_funding_rate(
        self,
        symbol: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {"symbol": symbol, "fundingRate": 0.00008, "timestamp": 1798560000000}


class TestAllCollectorsOffline(unittest.TestCase):
    def test_all_collectors_store_valid_non_lookahead_records_offline(self) -> None:
        fng_json = json.loads((FIXTURES_DIR / "fng_sample.json").read_text(encoding="utf-8"))
        gdelt_json = json.loads((FIXTURES_DIR / "gdelt_sample.json").read_text(encoding="utf-8"))
        reddit_json = json.loads((FIXTURES_DIR / "reddit_sample.json").read_text(encoding="utf-8"))

        now_fixed = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        sleeps: list[float] = []
        monotonic_t = [100.0]

        def clock() -> float:
            return monotonic_t[0]

        def sleep_fn(sec: float) -> None:
            sleeps.append(sec)
            monotonic_t[0] += sec

        reddit_client = RedditClient.from_env(
            environ={
                "REDDIT_CLIENT_ID": "dummy_id",
                "REDDIT_CLIENT_SECRET": "dummy_secret",
            },
            post_fn=lambda *_a, **_kw: _JsonResponse({"access_token": "tok", "expires_in": 3600}),
            get_fn=lambda *_a, **_kw: _JsonResponse(reddit_json),
            clock=clock,
            sleep_fn=sleep_fn,
        )

        with TemporalStore(":memory:") as store:
            n_fng = collect_fear_and_greed(
                store,
                limit=2,
                http_get=lambda *_a, **_kw: _JsonResponse(fng_json),
                now_fn=lambda: now_fixed,
            )
            n_fund = collect_bybit_funding(
                store,
                config=BybitFundingConfig(page_limit=10),
                client=_OfflineBybit(),
                now_fn=lambda: now_fixed,
            )
            n_gdelt = collect_gdelt_tone(
                store,
                rate_limiter=RateLimiter(5.0, clock=clock, sleep_fn=sleep_fn),
                http_get=lambda *_a, **_kw: _JsonResponse(gdelt_json),
                now_fn=lambda: now_fixed,
            )
            n_reddit = collect_reddit_posts(
                store,
                config=RedditConfig(subreddit="CryptoCurrency"),
                client=reddit_client,
                now_fn=lambda: now_fixed,
            )

            self.assertEqual((n_fng, n_fund, n_gdelt, n_reddit), (2, 2, 2, 1))
            self.assertEqual(store.count(), 7)

            # Query as of 2026-12-29 10:14 UTC:
            # - FNG for 2026-12-29 (ts 00:00) has available_at = 2026-12-30 00:00 -> hidden
            # - GDELT 10:00 bucket (15m) has available_at = 10:15 -> hidden
            # - Reddit post captured at 2026-12-30 12:00 -> hidden
            # - Bybit funding at 08:00 -> visible (1 record)
            early = datetime(2026, 12, 29, 10, 14, tzinfo=UTC)
            self.assertEqual(len(store.query_as_of("fear_and_greed", "CRYPTO_GLOBAL", early)), 1)
            self.assertEqual(len(store.query_as_of("gdelt_tone", "CRYPTO_NEWS", early)), 0)
            self.assertEqual(len(store.query_as_of("reddit_posts", "r/CryptoCurrency", early)), 0)
            self.assertEqual(len(store.query_as_of("bybit_funding", "BTC/USDT:USDT", early)), 1)
