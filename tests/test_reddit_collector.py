from __future__ import annotations

import unittest
from datetime import UTC, datetime
from typing import Any

import requests

from collectors.reddit_collector import (
    RedditClient,
    RedditCollectorError,
    RedditConfig,
    collect_reddit_posts,
    parse_reddit_listing,
)
from env_loader import MissingEnvError
from store import TemporalStore


class _FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, sec: float) -> None:
        self.sleeps.append(sec)
        self.now += sec


class _FakeResponse:
    def __init__(
        self,
        json_data: Any,
        *,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._json_data = json_data
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._json_data


class TestRedditCollector(unittest.TestCase):
    def test_from_env_requires_credentials_without_leaking_values(self) -> None:
        with self.assertRaises(MissingEnvError) as ctx:
            RedditClient.from_env(environ={"REDDIT_CLIENT_ID": "abc"})
        self.assertIn("REDDIT_CLIENT_SECRET", str(ctx.exception))
        self.assertNotIn("abc", str(ctx.exception))

    def test_oauth_flow_rate_limit_and_captured_at_store_insertion(self) -> None:
        clock = _FakeClock()
        post_calls: list[dict[str, Any]] = []
        get_calls: list[dict[str, Any]] = []

        def fake_post(url: str, **kwargs: Any) -> _FakeResponse:
            post_calls.append({"url": url, **kwargs})
            return _FakeResponse({"access_token": "tok-123", "expires_in": 3600})

        listing_payload = {
            "data": {
                "children": [
                    {
                        "data": {
                            "id": "p1",
                            "title": "Bitcoin discussion",
                            "created_utc": datetime(2026, 12, 30, 10, 0, tzinfo=UTC).timestamp(),
                            "score": 42,
                            "num_comments": 7,
                            "upvote_ratio": 0.91,
                        }
                    }
                ]
            }
        }

        def fake_get(url: str, **kwargs: Any) -> _FakeResponse:
            get_calls.append({"url": url, **kwargs})
            return _FakeResponse(
                listing_payload,
                headers={"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": "2"},
            )

        client = RedditClient.from_env(
            environ={
                "REDDIT_CLIENT_ID": "dummy_id",
                "REDDIT_CLIENT_SECRET": "dummy_secret",
            },
            min_interval_seconds=1.0,
            post_fn=fake_post,
            get_fn=fake_get,
            clock=clock.monotonic,
            sleep_fn=clock.sleep,
        )

        captured = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        with TemporalStore(":memory:") as store:
            inserted = collect_reddit_posts(
                store,
                config=RedditConfig(subreddit="CryptoCurrency", limit=10),
                client=client,
                now_fn=lambda: captured,
            )
            self.assertEqual(inserted, 1)
            self.assertEqual(len(post_calls), 1)
            self.assertEqual(len(get_calls), 1)
            # Token call + listing call + ratelimit reset sleep
            self.assertGreaterEqual(len(clock.sleeps), 2)
            # Before capture time, post must NOT be visible (anti-lookahead)
            self.assertEqual(
                store.query_as_of(
                    "reddit_posts",
                    "r/CryptoCurrency",
                    datetime(2026, 12, 30, 11, 59, tzinfo=UTC),
                ),
                [],
            )
            visible = store.query_as_of("reddit_posts", "r/CryptoCurrency", captured)
            self.assertEqual(len(visible), 1)
            self.assertEqual(visible[0].captured_at, captured)
            self.assertEqual(visible[0].available_at, captured)

    def test_invalid_payload_raises_cleanly(self) -> None:
        with self.assertRaises(RedditCollectorError):
            parse_reddit_listing({}, captured_at=datetime(2026, 12, 30, tzinfo=UTC))
