from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from store import TemporalStore
from store_trade_logger import SimulatedTradeEvent, TradeJournalError, TradeJournalLogger


class TestStoreTradeLogger(unittest.TestCase):
    def test_logs_dryrun_entry_and_exit_to_temporal_store(self) -> None:
        t_enter = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)
        t_exit = t_enter + timedelta(hours=2)

        with TemporalStore(":memory:") as store:
            journal = TradeJournalLogger(store, now_fn=lambda: t_exit)
            ok1 = journal.log_event(
                SimulatedTradeEvent(
                    trade_id="dry-1",
                    pair="BTC/USDT",
                    side="enter",
                    price=50000.0,
                    amount=0.001,
                    ts=t_enter,
                    strategy="BenchmarkStrategy",
                )
            )
            ok2 = journal.log_event(
                SimulatedTradeEvent(
                    trade_id="dry-1",
                    pair="BTC/USDT",
                    side="exit",
                    price=50500.0,
                    amount=0.001,
                    ts=t_exit,
                    strategy="BenchmarkStrategy",
                    profit_abs=0.5,
                    profit_ratio=0.01,
                )
            )
            self.assertTrue(ok1)
            self.assertTrue(ok2)
            logged = journal.query_trades("BTC/USDT", t_exit)
            self.assertEqual(len(logged), 2)
            self.assertEqual(logged[1].payload["profit_ratio"], 0.01)

    def test_rejects_non_dryrun_trade_event(self) -> None:
        with self.assertRaises(TradeJournalError):
            SimulatedTradeEvent(
                trade_id="live-1",
                pair="BTC/USDT",
                side="enter",
                price=50000.0,
                amount=0.001,
                ts=datetime(2026, 12, 30, 10, 0, tzinfo=UTC),
                strategy="BenchmarkStrategy",
                dry_run=False,
            )
