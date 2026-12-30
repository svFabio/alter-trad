"""Forward-only sentiment scoring layer with strict anti-lookahead guards."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import requests

from env_loader import require_env
from store import TemporalRecord, TemporalStore


logger = logging.getLogger(__name__)

DEFAULT_SOURCE = "sentiment_forward"
DEFAULT_MAX_AGE = timedelta(hours=24)

_POSITIVE_WORDS = frozenset(
    {
        "adoption",
        "approval",
        "approved",
        "bullish",
        "breakout",
        "etf",
        "gain",
        "gains",
        "growth",
        "inflow",
        "inflows",
        "institutional",
        "partnership",
        "rally",
        "surge",
        "upgrade",
    }
)
_NEGATIVE_WORDS = frozenset(
    {
        "ban",
        "bankrupt",
        "bankruptcy",
        "bearish",
        "crash",
        "exploit",
        "fraud",
        "hack",
        "hacked",
        "insolvency",
        "lawsuit",
        "liquidation",
        "outflow",
        "plunge",
        "rug",
        "sec",
        "selloff",
        "suspend",
    }
)
_TOKEN_RE = re.compile(r"[a-z]+")


class SentimentScorerError(RuntimeError):
    """Raised when forward sentiment scoring fails."""


class HistoricalLookaheadError(SentimentScorerError):
    """Raised when attempting to score historical texts with an LLM/forward scorer."""


class TextSentimentBackend(Protocol):
    """Protocol implemented by forward-only text sentiment scorers."""

    model_name: str

    def score_text(self, text: str) -> float:
        """Return sentiment polarity in [-1.0, +1.0]."""


@dataclass(frozen=True, slots=True)
class LocalCryptoSentimentScorer:
    """Zero-cost, deterministic local lexicon scorer for crypto headlines/posts."""

    model_name: str = "local-crypto-lexicon-v1"

    def score_text(self, text: str) -> float:
        """Score text polarity in [-1.0, +1.0] without network or API cost."""
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            return 0.0
        pos = sum(1 for tok in tokens if tok in _POSITIVE_WORDS)
        neg = sum(1 for tok in tokens if tok in _NEGATIVE_WORDS)
        total = pos + neg
        if total == 0:
            return 0.0
        return max(-1.0, min(1.0, (pos - neg) / total))


class ApiLLMSentimentScorer:
    """Optional API LLM scorer reading `LLM_API_KEY` from environment."""

    def __init__(
        self,
        *,
        api_key: str,
        endpoint: str = "https://api.openai.com/v1/chat/completions",
        model_name: str = "gpt-4o-mini",
        timeout_seconds: float = 15.0,
        post_fn: Callable[..., requests.Response] | None = None,
    ) -> None:
        if not api_key.strip():
            raise SentimentScorerError("LLM API key must not be empty.")
        self._api_key = api_key
        self._endpoint = endpoint
        self.model_name = model_name
        self._timeout = timeout_seconds
        self._post_fn = post_fn or requests.post

    @classmethod
    def from_env(
        cls,
        *,
        environ: Mapping[str, str] | None = None,
        endpoint: str = "https://api.openai.com/v1/chat/completions",
        model_name: str = "gpt-4o-mini",
        post_fn: Callable[..., requests.Response] | None = None,
    ) -> ApiLLMSentimentScorer:
        """Construct API LLM scorer reading LLM_API_KEY without exposing it."""
        env_vals = require_env(["LLM_API_KEY"], environ=environ)
        return cls(
            api_key=env_vals["LLM_API_KEY"],
            endpoint=endpoint,
            model_name=model_name,
            post_fn=post_fn,
        )

    def score_text(self, text: str) -> float:
        """Request numeric [-1, 1] sentiment score from configured LLM endpoint."""
        payload: dict[str, Any] = {
            "model": self.model_name,
            "temperature": 0.0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Respond ONLY with a float between -1.0 and 1.0 for crypto sentiment."
                    ),
                },
                {"role": "user", "content": text[:1000]},
            ],
        }
        try:
            resp = self._post_fn(
                self._endpoint,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data: Any = resp.json()
            raw = str(data["choices"][0]["message"]["content"]).strip()
            score = float(raw)
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
            raise SentimentScorerError(f"LLM sentiment scoring failed: {exc}") from exc

        if not -1.0 <= score <= 1.0:
            raise SentimentScorerError(f"LLM sentiment score out of [-1, 1]: {score}")
        return score


def score_forward_only(
    *,
    text: str,
    post_ts: datetime,
    symbol: str,
    backend: TextSentimentBackend | None = None,
    source: str = DEFAULT_SOURCE,
    max_age: timedelta = DEFAULT_MAX_AGE,
    now_fn: Callable[[], datetime] | None = None,
) -> TemporalRecord:
    """Score freshly captured text forward-only, rejecting historical backfill attempts."""
    if post_ts.tzinfo is None or post_ts.utcoffset() is None:
        raise SentimentScorerError("post_ts must be timezone-aware UTC.")
    post_utc = post_ts.astimezone(UTC)
    captured_at = (now_fn() if now_fn is not None else datetime.now(UTC)).astimezone(UTC)

    if captured_at - post_utc > max_age:
        raise HistoricalLookaheadError(
            "Refusing to score historical text with forward sentiment model "
            f"(age={captured_at - post_utc} > max_age={max_age}); use GDELT tone for history."
        )

    scorer = backend or LocalCryptoSentimentScorer()
    score = scorer.score_text(text)
    available_at = max(post_utc, captured_at)

    return TemporalRecord(
        source=source,
        symbol=symbol,
        ts=post_utc,
        available_at=available_at,
        captured_at=captured_at,
        payload={
            "sentiment_score": float(score),
            "model": scorer.model_name,
        },
    )


def score_and_store_forward(
    store: TemporalStore,
    *,
    text: str,
    post_ts: datetime,
    symbol: str,
    backend: TextSentimentBackend | None = None,
    max_age: timedelta = DEFAULT_MAX_AGE,
    now_fn: Callable[[], datetime] | None = None,
) -> bool:
    """Score a live text item forward-only and persist into `TemporalStore`."""
    rec = score_forward_only(
        text=text,
        post_ts=post_ts,
        symbol=symbol,
        backend=backend,
        max_age=max_age,
        now_fn=now_fn,
    )
    return store.insert(rec, on_duplicate="ignore")
