"""Collector for crypto subreddit posts via Reddit OAuth2 free-tier API."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import requests

from env_loader import require_env
from store import TemporalRecord, TemporalStore


logger = logging.getLogger(__name__)

REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"  # noqa: S105
REDDIT_OAUTH_BASE = "https://oauth.reddit.com"
DEFAULT_SOURCE = "reddit_posts"
DEFAULT_USER_AGENT = "alter-trad/0.1 (research dry-run; contact=svfabio)"


class RedditCollectorError(RuntimeError):
    """Raised when Reddit OAuth2 authentication or listing fetch fails."""


@dataclass(frozen=True, slots=True)
class RedditConfig:
    """Configuration for Reddit free-tier API collection."""

    subreddit: str = "CryptoCurrency"
    limit: int = 25
    source: str = DEFAULT_SOURCE
    user_agent: str = DEFAULT_USER_AGENT
    min_interval_seconds: float = 1.0
    timeout_seconds: float = 15.0

    @property
    def symbol(self) -> str:
        """Normalized store symbol for the target subreddit."""
        cleaned = self.subreddit.strip().removeprefix("r/").removeprefix("/r/")
        return f"r/{cleaned}"


class RedditClient:
    """Authenticated Reddit OAuth2 client honoring free-tier rate limits."""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        user_agent: str = DEFAULT_USER_AGENT,
        min_interval_seconds: float = 1.0,
        timeout_seconds: float = 15.0,
        post_fn: Callable[..., requests.Response] | None = None,
        get_fn: Callable[..., requests.Response] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if not client_id.strip() or not client_secret.strip():
            raise RedditCollectorError("Reddit client_id and client_secret must be non-empty.")
        self._client_id = client_id
        self._client_secret = client_secret
        self._user_agent = user_agent
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._timeout = timeout_seconds
        self._post_fn = post_fn or requests.post
        self._get_fn = get_fn or requests.get
        self._clock = clock
        self._sleep_fn = sleep_fn
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0
        self._last_request_at: float | None = None

    @classmethod
    def from_env(
        cls,
        *,
        environ: Mapping[str, str] | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        min_interval_seconds: float = 1.0,
        timeout_seconds: float = 15.0,
        post_fn: Callable[..., requests.Response] | None = None,
        get_fn: Callable[..., requests.Response] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> RedditClient:
        """Instantiate RedditClient reading REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET from env."""
        creds = require_env(["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"], environ=environ)
        return cls(
            client_id=creds["REDDIT_CLIENT_ID"],
            client_secret=creds["REDDIT_CLIENT_SECRET"],
            user_agent=user_agent,
            min_interval_seconds=min_interval_seconds,
            timeout_seconds=timeout_seconds,
            post_fn=post_fn,
            get_fn=get_fn,
            clock=clock,
            sleep_fn=sleep_fn,
        )

    def _throttle(self) -> None:
        now = self._clock()
        if self._last_request_at is not None:
            remaining = self._min_interval - (now - self._last_request_at)
            if remaining > 0:
                self._sleep_fn(remaining)
                now = self._clock()
        self._last_request_at = now

    def _ensure_token(self) -> str:
        now = self._clock()
        if self._access_token is not None and now < self._token_expires_at - 30.0:
            return self._access_token

        self._throttle()
        try:
            resp = self._post_fn(
                REDDIT_TOKEN_URL,
                auth=(self._client_id, self._client_secret),
                data={"grant_type": "client_credentials"},
                headers={"User-Agent": self._user_agent},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            body = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise RedditCollectorError(f"Reddit OAuth2 token request failed: {exc}") from exc

        token = body.get("access_token") if isinstance(body, Mapping) else None
        if not isinstance(token, str) or not token.strip():
            raise RedditCollectorError("Reddit OAuth2 response missing access_token.")

        expires_in = float(body.get("expires_in", 3600))
        self._access_token = token
        self._token_expires_at = self._clock() + expires_in
        return token

    def fetch_new_posts(self, subreddit: str, *, limit: int = 25) -> Mapping[str, Any]:
        """Fetch latest posts from `r/<subreddit>/new` respecting rate headers."""
        if not 1 <= limit <= 100:
            raise ValueError("Reddit listing limit must be in [1, 100].")

        clean_sub = subreddit.strip().removeprefix("r/").removeprefix("/r/")
        if not clean_sub:
            raise ValueError("subreddit must be non-empty.")

        token = self._ensure_token()
        self._throttle()

        try:
            query_params: dict[str, str | int] = {"limit": limit, "raw_json": 1}
            resp = self._get_fn(
                f"{REDDIT_OAUTH_BASE}/r/{clean_sub}/new",
                params=query_params,
                headers={
                    "Authorization": f"bearer {token}",
                    "User-Agent": self._user_agent,
                },
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise RedditCollectorError(
                f"Reddit listing fetch failed for r/{clean_sub}: {exc}"
            ) from exc

        headers = getattr(resp, "headers", {}) or {}
        remaining_raw = headers.get("X-Ratelimit-Remaining")
        reset_raw = headers.get("X-Ratelimit-Reset")
        if remaining_raw is not None and reset_raw is not None:
            try:
                if float(remaining_raw) <= 0.0 and float(reset_raw) > 0.0:
                    self._sleep_fn(min(float(reset_raw), 60.0))
            except (TypeError, ValueError):
                pass

        if not isinstance(data, Mapping):
            raise RedditCollectorError("Reddit listing payload must be a JSON object.")
        return data


def parse_reddit_listing(
    listing: Mapping[str, Any],
    *,
    captured_at: datetime,
    source: str = DEFAULT_SOURCE,
    symbol: str = "r/CryptoCurrency",
) -> list[TemporalRecord]:
    """Parse Reddit listing JSON into TemporalRecord objects with forward-only availability."""
    data = listing.get("data")
    if not isinstance(data, Mapping) or not isinstance(data.get("children"), list):
        raise RedditCollectorError("Reddit listing payload missing 'data.children' list.")

    capture_utc = captured_at.astimezone(UTC)
    records: list[TemporalRecord] = []

    for child in data["children"]:
        if not isinstance(child, Mapping) or not isinstance(child.get("data"), Mapping):
            raise RedditCollectorError("Reddit child entry missing 'data' object.")
        post = child["data"]
        post_id = str(post.get("id", "")).strip()
        created_utc = post.get("created_utc")
        if not post_id or created_utc is None:
            raise RedditCollectorError(f"Reddit post missing 'id' or 'created_utc': {post!r}")

        try:
            ts_utc = datetime.fromtimestamp(float(created_utc), tz=UTC)
        except (TypeError, ValueError) as exc:
            raise RedditCollectorError(f"Invalid Reddit created_utc: {created_utc!r}") from exc

        # Forward-only rule: text sentiment/posts become available only once captured.
        available_at = max(ts_utc, capture_utc)

        records.append(
            TemporalRecord(
                source=source,
                symbol=symbol,
                ts=ts_utc,
                available_at=available_at,
                captured_at=capture_utc,
                payload={
                    "post_id": post_id,
                    "title": str(post.get("title", "")),
                    "score": int(post.get("score", 0)),
                    "num_comments": int(post.get("num_comments", 0)),
                    "upvote_ratio": float(post.get("upvote_ratio", 0.0)),
                },
            )
        )

    records.sort(key=lambda rec: rec.ts)
    return records


def collect_reddit_posts(
    store: TemporalStore,
    *,
    config: RedditConfig | None = None,
    client: RedditClient | None = None,
    environ: Mapping[str, str] | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    """Fetch subreddit posts via OAuth2 free-tier API and store idempotently."""
    cfg = config or RedditConfig()
    active_client = client or RedditClient.from_env(
        environ=environ,
        user_agent=cfg.user_agent,
        min_interval_seconds=cfg.min_interval_seconds,
        timeout_seconds=cfg.timeout_seconds,
    )
    captured_at = (now_fn() if now_fn is not None else datetime.now(UTC)).astimezone(UTC)
    listing = active_client.fetch_new_posts(cfg.subreddit, limit=cfg.limit)
    records = parse_reddit_listing(
        listing,
        captured_at=captured_at,
        source=cfg.source,
        symbol=cfg.symbol,
    )
    inserted = store.insert_many(records, on_duplicate="ignore")
    logger.info("Reddit collected=%d inserted=%d symbol=%s", len(records), inserted, cfg.symbol)
    return inserted
