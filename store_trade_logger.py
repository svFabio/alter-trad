"""Trade journal logger persisting simulated dry-run trades back into TemporalStore."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from store import TemporalRecord, TemporalStore


DEFAULT_SOURCE = "dryrun_trades"


class TradeJournalError(ValueError):
    """Raised when logging a trade event violates dry-run or schema rules."""


@dataclass(frozen=True, slots=True)
class SimulatedTradeEvent:
    """Simulated order/trade execution event returned to TemporalStore."""

    trade_id: str
    pair: str
    side: Literal["enter", "exit"]
    price: float
    amount: float
    ts: datetime
    strategy: str
    profit_abs: float = 0.0
    profit_ratio: float = 0.0
    dry_run: bool = True

    def __post_init__(self) -> None:
        if not self.dry_run:
            raise TradeJournalError("Real-money trades are forbidden; dry_run must be True.")
        if not self.trade_id.strip():
            raise TradeJournalError("trade_id must be non-empty.")
        if not self.pair.strip():
            raise TradeJournalError("pair must be non-empty.")
        if self.side not in ("enter", "exit"):
            raise TradeJournalError(f"Unsupported trade side {self.side!r}.")
        if self.price <= 0 or self.amount <= 0:
            raise TradeJournalError("price and amount must be strictly positive.")


class TradeJournalLogger:
    """Persists simulated dry-run trade events into `TemporalStore`."""

    def __init__(
        self,
        store: TemporalStore,
        *,
        source: str = DEFAULT_SOURCE,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._source = source
        self._now_fn = now_fn or (lambda: datetime.now(UTC))

    def log_event(self, event: SimulatedTradeEvent) -> bool:
        """Persist a simulated trade event idempotently with real UTC timestamps."""
        if not event.dry_run:
            raise TradeJournalError("Refusing to log non-dry-run trade.")
        captured_at = self._now_fn().astimezone(UTC)
        ts_utc = event.ts.astimezone(UTC)
        available_at = max(ts_utc, captured_at)

        rec = TemporalRecord(
            source=self._source,
            symbol=event.pair,
            ts=ts_utc,
            available_at=available_at,
            captured_at=captured_at,
            payload={
                "trade_id": event.trade_id,
                "side": event.side,
                "price": float(event.price),
                "amount": float(event.amount),
                "strategy": event.strategy,
                "profit_abs": float(event.profit_abs),
                "profit_ratio": float(event.profit_ratio),
                "dry_run": True,
            },
        )
        return self._store.insert(rec, on_duplicate="ignore")

    def query_trades(self, pair: str, as_of: datetime) -> list[TemporalRecord]:
        """Return simulated trades logged for `pair` observable at `as_of`."""
        return self._store.query_as_of(self._source, pair, as_of)
