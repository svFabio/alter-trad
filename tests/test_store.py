from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from store import (
    DiscontinuityError,
    DuplicateRecordError,
    TemporalIntegrityError,
    TemporalRecord,
    TemporalStore,
    TemporalStoreError,
)


def _utc(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
    microsecond: int = 0,
) -> datetime:
    return datetime(year, month, day, hour, minute, second, microsecond, tzinfo=UTC)


class TestTemporalValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.store = TemporalStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_temporal_integrity_error_is_value_error(self) -> None:
        self.assertTrue(issubclass(TemporalIntegrityError, ValueError))

    def test_reject_missing_or_none_ts_and_available_at(self) -> None:
        valid_dt = _utc(2026, 1, 1, 0, 0)

        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord(
                source="fear_greed",
                symbol="BTC/USDT",
                ts=None,  # type: ignore[arg-type]
                available_at=valid_dt,
                payload={"value": 50},
            )

        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord(
                source="fear_greed",
                symbol="BTC/USDT",
                ts=valid_dt,
                available_at=None,  # type: ignore[arg-type]
                payload={"value": 50},
            )

        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord.from_mapping(
                {
                    "source": "fear_greed",
                    "symbol": "BTC/USDT",
                    "available_at": valid_dt,
                    "payload": {"value": 50},
                }
            )

        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord.from_mapping(
                {
                    "source": "fear_greed",
                    "symbol": "BTC/USDT",
                    "ts": valid_dt,
                    "payload": {"value": 50},
                }
            )

        with self.assertRaises(TemporalIntegrityError):
            self.store.insert(
                source="fear_greed",
                symbol="BTC/USDT",
                ts=None,
                available_at=valid_dt,
                payload={"value": 50},
            )

        with self.assertRaises(TemporalIntegrityError):
            self.store.insert(
                source="fear_greed",
                symbol="BTC/USDT",
                ts=valid_dt,
                available_at="",
                payload={"value": 50},
            )

    def test_reject_empty_source_or_symbol(self) -> None:
        dt = _utc(2026, 1, 1)
        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord(
                source="   ",
                symbol="BTC/USDT",
                ts=dt,
                available_at=dt,
                payload={"value": 1},
            )
        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord(
                source="gdelt",
                symbol="",
                ts=dt,
                available_at=dt,
                payload={"value": 1},
            )

    def test_reject_naive_datetimes_and_ambiguous_strings(self) -> None:
        aware = _utc(2026, 1, 1, 12, 0)
        naive = datetime(2026, 1, 1, 12, 0)

        with self.assertRaises(TemporalIntegrityError):
            self.store.insert(
                source="gdelt",
                symbol="BTC",
                ts=naive,
                available_at=aware,
                payload={"tone": 0.5},
            )

        with self.assertRaises(TemporalIntegrityError):
            self.store.insert(
                source="gdelt",
                symbol="BTC",
                ts=aware,
                available_at=naive,
                payload={"tone": 0.5},
            )

        with self.assertRaises(TemporalIntegrityError):
            self.store.insert(
                source="gdelt",
                symbol="BTC",
                ts=aware,
                available_at=aware,
                captured_at=naive,
                payload={"tone": 0.5},
            )

        for bad_ts in ("2026-01-01T12:00:00", "2026-01-01", "not-a-date", True, float("nan")):
            with self.subTest(bad_ts=bad_ts), self.assertRaises(TemporalIntegrityError):
                self.store.insert(
                    source="gdelt",
                    symbol="BTC",
                    ts=bad_ts,  # type: ignore[arg-type]
                    available_at=aware,
                    payload={"tone": 0.5},
                )

        with self.assertRaises(TemporalIntegrityError):
            self.store.query_as_of("gdelt", "BTC", as_of=naive)

    def test_accept_and_normalize_aware_iso_offset_and_epoch_to_utc(self) -> None:
        minus_4 = timezone(timedelta(hours=-4))
        ts_local = datetime(2026, 1, 1, 8, 0, tzinfo=minus_4)  # 12:00 UTC
        avail_iso = "2026-01-01T14:30:00+02:00"  # 12:30 UTC
        epoch_captured = 1767270600  # 2026-01-01T12:30:00Z

        self.store.insert(
            source="funding",
            symbol="BTC/USDT:USDT",
            ts=ts_local,
            available_at=avail_iso,
            captured_at=epoch_captured,
            payload={"rate": 0.0001},
        )

        rows = self.store.query_as_of("funding", "BTC/USDT:USDT", as_of="2026-01-01T12:30:00Z")
        self.assertEqual(len(rows), 1)
        rec = rows[0]
        self.assertEqual(rec.ts, _utc(2026, 1, 1, 12, 0))
        self.assertEqual(rec.available_at, _utc(2026, 1, 1, 12, 30))
        self.assertEqual(rec.ts.tzinfo, UTC)
        self.assertEqual(rec.available_at.tzinfo, UTC)
        self.assertIsNotNone(rec.captured_at)
        assert rec.captured_at is not None
        self.assertEqual(rec.captured_at.tzinfo, UTC)

    def test_reject_available_at_before_ts_at_ingestion_and_sqlite_level(self) -> None:
        ts = _utc(2026, 1, 2, 0, 0)
        earlier = _utc(2026, 1, 1, 23, 59, 59)

        with self.assertRaises(TemporalIntegrityError):
            TemporalRecord(
                source="fear_greed",
                symbol="GLOBAL",
                ts=ts,
                available_at=earlier,
                payload={"value": 42},
            )

        with self.assertRaises(TemporalIntegrityError):
            self.store.insert(
                source="fear_greed",
                symbol="GLOBAL",
                ts=ts,
                available_at=earlier,
                payload={"value": 42},
            )
        self.assertEqual(self.store.count(), 0)

        # Boundary: available_at == ts must succeed
        self.store.insert(
            source="fear_greed",
            symbol="GLOBAL",
            ts=ts,
            available_at=ts,
            payload={"value": 42},
        )
        self.assertEqual(self.store.count(), 1)

        # Defense in depth: SQLite CHECK constraint blocks raw SQL future leakage
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._conn.execute(
                """
                INSERT INTO records (
                    source, symbol, ts, ts_us, available_at, available_at_us,
                    captured_at, captured_at_us, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
                """,
                (
                    "raw",
                    "BTC",
                    "2026-01-02T00:00:00+00:00",
                    2000,
                    "2026-01-01T00:00:00+00:00",
                    1000,
                    "{}",
                    "2026-01-02T00:00:00+00:00",
                ),
            )

    def test_insert_many_is_atomic_on_causal_violation(self) -> None:
        t1 = _utc(2026, 1, 1, 0, 0)
        t2 = _utc(2026, 1, 1, 1, 0)
        bad_avail = _utc(2026, 1, 1, 0, 30)

        batch = [
            TemporalRecord("gdelt", "BTC", t1, t1, {"tone": 1.0}),
            {
                "source": "gdelt",
                "symbol": "BTC",
                "ts": t2,
                "available_at": bad_avail,
                "payload": {"tone": 2.0},
            },
        ]
        with self.assertRaises(TemporalIntegrityError):
            self.store.insert_many(batch)
        self.assertEqual(self.store.count(), 0)


class TestDuplicatesAndDiscontinuities(unittest.TestCase):
    def setUp(self) -> None:
        self.store = TemporalStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_duplicate_strict_raise_preserves_original(self) -> None:
        ts = _utc(2026, 1, 1, 0, 0)
        avail = _utc(2026, 1, 1, 0, 5)
        self.store.insert(
            source="funding",
            symbol="BTC/USDT:USDT",
            ts=ts,
            available_at=avail,
            payload={"rate": 0.0001},
        )

        with self.assertRaises(DuplicateRecordError):
            self.store.insert(
                source="funding",
                symbol="BTC/USDT:USDT",
                ts=ts,
                available_at=avail,
                payload={"rate": 0.9999},
            )

        rows = self.store.query_as_of("funding", "BTC/USDT:USDT", as_of=avail)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].payload, {"rate": 0.0001})

        # Different source or symbol at the same ts is allowed
        self.store.insert(
            source="funding",
            symbol="ETH/USDT:USDT",
            ts=ts,
            available_at=avail,
            payload={"rate": 0.0002},
        )
        self.assertEqual(self.store.count(), 2)

    def test_duplicate_policies_ignore_and_replace_and_batch(self) -> None:
        ts = _utc(2026, 1, 1, 0, 0)
        avail_1 = _utc(2026, 1, 1, 0, 5)
        avail_2 = _utc(2026, 1, 1, 0, 10)

        inserted = self.store.insert(
            source="reddit",
            symbol="BTC",
            ts=ts,
            available_at=avail_1,
            payload={"mentions": 10},
        )
        self.assertTrue(inserted)

        skipped = self.store.insert(
            source="reddit",
            symbol="BTC",
            ts=ts,
            available_at=avail_2,
            payload={"mentions": 99},
            on_duplicate="ignore",
        )
        self.assertFalse(skipped)
        self.assertEqual(
            self.store.query_as_of("reddit", "BTC", as_of=avail_2)[0].payload,
            {"mentions": 10},
        )

        replaced = self.store.insert(
            source="reddit",
            symbol="BTC",
            ts=ts,
            available_at=avail_2,
            payload={"mentions": 42},
            on_duplicate="replace",
        )
        self.assertTrue(replaced)
        rows = self.store.query_as_of("reddit", "BTC", as_of=avail_2)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].payload, {"mentions": 42})
        self.assertEqual(rows[0].available_at, avail_2)

        with self.assertRaises(ValueError):
            self.store.insert(
                source="reddit",
                symbol="BTC",
                ts=ts,
                available_at=avail_2,
                payload={"mentions": 1},
                on_duplicate="invalid",  # type: ignore[arg-type]
            )

    def test_insert_many_batch_duplicates_raise_atomically(self) -> None:
        t1 = _utc(2026, 1, 1, 0, 0)
        t2 = _utc(2026, 1, 1, 1, 0)
        batch = [
            TemporalRecord("gdelt", "BTC", t1, t1, {"tone": 1.0}),
            TemporalRecord("gdelt", "BTC", t2, t2, {"tone": 2.0}),
            TemporalRecord("gdelt", "BTC", t1, t1, {"tone": 3.0}),
        ]
        with self.assertRaises(DuplicateRecordError):
            self.store.insert_many(batch, on_duplicate="raise")
        self.assertEqual(self.store.count(), 0)

        inserted_ignore = self.store.insert_many(batch, on_duplicate="ignore")
        self.assertEqual(inserted_ignore, 2)
        rows = self.store.query_as_of("gdelt", "BTC", as_of=t2)
        self.assertEqual([r.payload["tone"] for r in rows], [1.0, 2.0])

    def test_detect_gaps_hourly_and_daily(self) -> None:
        hours = [0, 1, 3, 6]
        for h in hours:
            ts = _utc(2026, 1, 1, h, 0)
            self.store.insert(
                source="ohlcv",
                symbol="BTC/USDT",
                ts=ts,
                available_at=ts + timedelta(hours=1),
                payload={"close": 100.0 + h},
            )

        gaps = self.store.detect_gaps("ohlcv", "BTC/USDT", timedelta(hours=1))
        self.assertEqual(len(gaps), 2)
        self.assertEqual(gaps[0].missing_timestamps, (_utc(2026, 1, 1, 2, 0),))
        self.assertEqual(gaps[0].missing_count, 1)
        self.assertEqual(
            gaps[1].missing_timestamps,
            (_utc(2026, 1, 1, 4, 0), _utc(2026, 1, 1, 5, 0)),
        )
        self.assertEqual(gaps[1].missing_count, 2)

        with self.assertRaises(DiscontinuityError):
            self.store.validate_continuity("ohlcv", "BTC/USDT", timedelta(hours=1))

        # Daily series with a missing day
        for day in (1, 2, 4):
            ts = _utc(2026, 2, day)
            self.store.insert(
                source="fear_greed",
                symbol="GLOBAL",
                ts=ts,
                available_at=ts + timedelta(days=1),
                payload={"value": 50 + day},
            )
        daily_gaps = self.store.detect_gaps("fear_greed", "GLOBAL", timedelta(days=1))
        self.assertEqual(len(daily_gaps), 1)
        self.assertEqual(daily_gaps[0].missing_timestamps, (_utc(2026, 2, 3),))

    def test_detect_gaps_with_bounds_and_non_multiple_step(self) -> None:
        self.store.insert(
            source="series",
            symbol="BTC",
            ts=_utc(2026, 1, 1, 1, 0),
            available_at=_utc(2026, 1, 1, 1, 0),
            payload={"v": 1},
        )
        self.store.insert(
            source="series",
            symbol="BTC",
            ts=_utc(2026, 1, 1, 2, 30),  # 1.5h later -> discontinuity for 1h interval
            available_at=_utc(2026, 1, 1, 2, 30),
            payload={"v": 2},
        )
        gaps = self.store.detect_gaps(
            "series",
            "BTC",
            timedelta(hours=1),
            start=_utc(2026, 1, 1, 0, 0),
            end=_utc(2026, 1, 1, 4, 0),
        )
        # Leading gap at 00:00, internal discontinuity at 02:00, trailing gap at 03:30
        self.assertEqual(len(gaps), 3)
        self.assertEqual(gaps[0].missing_timestamps, (_utc(2026, 1, 1, 0, 0),))
        self.assertEqual(gaps[1].missing_timestamps, (_utc(2026, 1, 1, 2, 0),))
        self.assertEqual(gaps[2].missing_timestamps, (_utc(2026, 1, 1, 3, 30),))

        with self.assertRaises(ValueError):
            self.store.detect_gaps("series", "BTC", timedelta(0))

    def test_insert_many_strict_continuity_rejects_gaps_atomically(self) -> None:
        self.store.insert(
            source="funding",
            symbol="BTC",
            ts=_utc(2026, 1, 1, 0, 0),
            available_at=_utc(2026, 1, 1, 0, 0),
            payload={"r": 1},
        )

        # Missing 08:00 when interval is 8h -> should fail and roll back 16:00
        gapped_batch = [
            TemporalRecord(
                "funding",
                "BTC",
                _utc(2026, 1, 1, 16, 0),
                _utc(2026, 1, 1, 16, 0),
                {"r": 2},
            )
        ]
        with self.assertRaises(DiscontinuityError):
            self.store.insert_many(
                gapped_batch,
                expected_interval=timedelta(hours=8),
                allow_gaps=False,
            )
        self.assertEqual(self.store.count("funding", "BTC"), 1)

        # Continuous batch succeeds
        valid_batch = [
            TemporalRecord(
                "funding",
                "BTC",
                _utc(2026, 1, 1, 8, 0),
                _utc(2026, 1, 1, 8, 0),
                {"r": 2},
            ),
            TemporalRecord(
                "funding",
                "BTC",
                _utc(2026, 1, 1, 16, 0),
                _utc(2026, 1, 1, 16, 0),
                {"r": 3},
            ),
        ]
        inserted = self.store.insert_many(
            valid_batch,
            expected_interval=timedelta(hours=8),
            allow_gaps=False,
        )
        self.assertEqual(inserted, 2)
        self.assertEqual(self.store.count("funding", "BTC"), 3)
        self.assertEqual(self.store.detect_gaps("funding", "BTC", timedelta(hours=8)), [])


class TestAsOfAntiLookaheadAndPersistence(unittest.TestCase):
    def test_query_as_of_never_leaks_future_available_at(self) -> None:
        with TemporalStore(":memory:") as store:
            # Record for Jan 1 candle, only available on Jan 2 00:00 UTC (conservative lag)
            jan1 = _utc(2026, 1, 1, 0, 0)
            jan2 = _utc(2026, 1, 2, 0, 0)
            jan3 = _utc(2026, 1, 3, 0, 0)

            # Insert out of chronological ts order to verify ORDER BY ts
            store.insert(
                source="fear_greed",
                symbol="GLOBAL",
                ts=jan2,
                available_at=jan3,
                payload={"value": 70},
            )
            store.insert(
                source="fear_greed",
                symbol="GLOBAL",
                ts=jan1,
                available_at=jan2,
                payload={"value": 30},
            )

            # At candle_time = Jan 1 12:00 UTC, ts <= candle_time is true for jan1,
            # but available_at > candle_time, so NOTHING may be returned!
            at_jan1_noon = store.query_as_of(
                "fear_greed",
                "GLOBAL",
                as_of=_utc(2026, 1, 1, 12, 0),
            )
            self.assertEqual(at_jan1_noon, [])
            self.assertIsNone(
                store.latest_as_of("fear_greed", "GLOBAL", as_of=_utc(2026, 1, 1, 23, 59, 59))
            )

            # At Jan 2 00:00 UTC, jan1 becomes available; jan2 is still unavailable
            at_jan2_open = store.query_as_of("fear_greed", "GLOBAL", as_of=jan2)
            self.assertEqual([r.ts for r in at_jan2_open], [jan1])
            self.assertEqual(at_jan2_open[0].payload, {"value": 30})
            latest_jan2 = store.latest_as_of("fear_greed", "GLOBAL", as_of=jan2)
            self.assertIsNotNone(latest_jan2)
            assert latest_jan2 is not None
            self.assertEqual(latest_jan2.ts, jan1)

            # At Jan 3 00:00 UTC, both are available and ordered by ts ASC
            at_jan3_open = store.query_as_of("fear_greed", "GLOBAL", as_of=jan3)
            self.assertEqual([r.ts for r in at_jan3_open], [jan1, jan2])

            # Range filtering & limit
            sliced = store.query_as_of(
                "fear_greed",
                "GLOBAL",
                as_of=jan3,
                start=jan1,
                end=jan2,
                limit=1,
            )
            self.assertEqual([r.ts for r in sliced], [jan1])

    def test_sqlite_file_persistence_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "nested" / "temporal_store.sqlite"
            ts = _utc(2026, 3, 15, 14, 30, 12, 123456)
            avail = _utc(2026, 3, 15, 14, 35, 0, 654321)
            captured = _utc(2026, 3, 15, 14, 35, 1)
            payload = {
                "tone": -1.25,
                "articles": 14,
                "tags": ["btc", "etf"],
                "meta": {"verified": True},
            }

            with TemporalStore(db_path) as writer:
                writer.insert(
                    source="gdelt",
                    symbol="BTC",
                    ts=ts,
                    available_at=avail,
                    captured_at=captured,
                    payload=payload,
                )

            self.assertTrue(db_path.exists())

            with TemporalStore(db_path) as reader:
                rows = reader.query_as_of("gdelt", "BTC", as_of=avail)
                self.assertEqual(len(rows), 1)
                rec = rows[0]
                self.assertEqual(rec.source, "gdelt")
                self.assertEqual(rec.symbol, "BTC")
                self.assertEqual(rec.ts, ts)
                self.assertEqual(rec.available_at, avail)
                self.assertEqual(rec.captured_at, captured)
                self.assertEqual(rec.payload, payload)

    def test_edge_cases_invalid_payload_bounds_isolation_and_closed_store(self) -> None:
        dt = _utc(2026, 1, 1, 0, 0)
        with TemporalStore(":memory:") as store:
            with self.assertRaises(TemporalIntegrityError):
                store.insert(
                    source="gdelt",
                    symbol="BTC",
                    ts=dt,
                    available_at=dt,
                    payload={"tone": float("nan")},
                )
            with self.assertRaises(TemporalIntegrityError):
                store.insert(
                    source="gdelt",
                    symbol="BTC",
                    ts=dt,
                    available_at=dt,
                    payload=[1, 2, 3],  # type: ignore[arg-type]
                )

            store.insert(source="gdelt", symbol="BTC", ts=dt, available_at=dt, payload={"v": 1})
            store.insert(source="reddit", symbol="BTC", ts=dt, available_at=dt, payload={"v": 2})
            self.assertEqual(len(store.query_as_of("gdelt", "BTC", as_of=dt)), 1)
            self.assertEqual(store.query_as_of("gdelt", "ETH", as_of=dt), [])

            with self.assertRaises(ValueError):
                store.query_as_of("gdelt", "BTC", as_of=dt, start=dt + timedelta(hours=1), end=dt)
            with self.assertRaises(ValueError):
                store.query_as_of("gdelt", "BTC", as_of=dt, limit=-1)

        with self.assertRaises(TemporalStoreError):
            store.count()


if __name__ == "__main__":
    unittest.main()
