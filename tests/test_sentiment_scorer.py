from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from typing import Any

from env_loader import MissingEnvError
from research.sentiment_scorer import (
    ApiLLMSentimentScorer,
    HistoricalLookaheadError,
    LocalCryptoSentimentScorer,
    score_and_store_forward,
    score_forward_only,
)
from store import TemporalStore


class _FakeLLMResp:
    def __init__(self, content: str) -> None:
        self._content = content

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return {"choices": [{"message": {"content": self._content}}]}


class TestSentimentScorer(unittest.TestCase):
    def test_historical_text_is_rejected_with_lookahead_error(self) -> None:
        now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        old_ts = now - timedelta(days=3)
        with self.assertRaises(HistoricalLookaheadError):
            score_forward_only(
                text="Bitcoin ETF approved!",
                post_ts=old_ts,
                symbol="BTC/USDT",
                now_fn=lambda: now,
            )

    def test_local_scorer_forward_sets_captured_and_available_at(self) -> None:
        now = datetime(2026, 12, 30, 12, 5, tzinfo=UTC)
        post_ts = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        with TemporalStore(":memory:") as store:
            ok = score_and_store_forward(
                store,
                text="Institutional adoption and bullish breakout",
                post_ts=post_ts,
                symbol="BTC/USDT",
                backend=LocalCryptoSentimentScorer(),
                now_fn=lambda: now,
            )
            self.assertTrue(ok)
            recs = store.query_as_of("sentiment_forward", "BTC/USDT", now)
            self.assertEqual(len(recs), 1)
            self.assertGreater(recs[0].payload["sentiment_score"], 0.0)
            self.assertEqual(recs[0].available_at, now)
            self.assertEqual(recs[0].captured_at, now)

    def test_api_llm_scorer_reads_env_and_parses_score(self) -> None:
        with self.assertRaises(MissingEnvError):
            ApiLLMSentimentScorer.from_env(environ={})

        scorer = ApiLLMSentimentScorer.from_env(
            environ={"LLM_API_KEY": "dummy_llm_key"},
            post_fn=lambda *_a, **_kw: _FakeLLMResp("-0.65"),
        )
        now = datetime(2026, 12, 30, 12, 1, tzinfo=UTC)
        rec = score_forward_only(
            text="Major exchange hack reported",
            post_ts=datetime(2026, 12, 30, 12, 0, tzinfo=UTC),
            symbol="BTC/USDT",
            backend=scorer,
            now_fn=lambda: now,
        )
        self.assertAlmostEqual(rec.payload["sentiment_score"], -0.65)
