"""Temporal data store with strict UTC and anti-lookahead validation."""

from __future__ import annotations

import itertools
import json
import math
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Self


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_VALID_DUPLICATE_POLICIES = frozenset({"raise", "ignore", "replace"})

TimestampLike = datetime | str | int | float
DuplicatePolicy = Literal["raise", "ignore", "replace"]


class TemporalStoreError(ValueError):
    """Base error raised by the temporal store."""


class TemporalIntegrityError(TemporalStoreError):
    """Raised when timestamp presence, timezone awareness, or causality is violated."""


class DuplicateRecordError(TemporalStoreError):
    """Raised when inserting a duplicate (source, symbol, ts) in strict mode."""


class DiscontinuityError(TemporalStoreError):
    """Raised when expected temporal continuity has missing intervals."""


def parse_utc_timestamp(value: TimestampLike, *, field_name: str = "timestamp") -> datetime:
    """Parse and normalize a timestamp into a timezone-aware UTC datetime.

    Rejects None, booleans, non-finite numbers, naive datetimes, and strings
    without an explicit timezone offset or 'Z' suffix.
    """
    if value is None or isinstance(value, bool):
        raise TemporalIntegrityError(f"Field '{field_name}' must be a valid UTC timestamp.")

    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise TemporalIntegrityError(
                f"Field '{field_name}' must be timezone-aware; naive datetime is not allowed."
            )
        return value.astimezone(UTC)

    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise TemporalIntegrityError(f"Field '{field_name}' must not be empty.")
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise TemporalIntegrityError(
                f"Field '{field_name}' is not a valid ISO-8601 timestamp: {value!r}"
            ) from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise TemporalIntegrityError(
                f"Field '{field_name}' must include an explicit timezone offset or 'Z'."
            )
        return parsed.astimezone(UTC)

    if isinstance(value, int | float):
        if not math.isfinite(value):
            raise TemporalIntegrityError(f"Field '{field_name}' must be a finite epoch number.")
        try:
            return datetime.fromtimestamp(value, tz=UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise TemporalIntegrityError(
                f"Field '{field_name}' epoch value is out of range: {value!r}"
            ) from exc

    raise TemporalIntegrityError(
        f"Field '{field_name}' has unsupported timestamp type: {type(value).__name__}"
    )


def _dt_to_us(dt: datetime) -> int:
    delta = dt.astimezone(UTC) - _EPOCH
    return _td_to_us(delta)


def _td_to_us(delta: timedelta) -> int:
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def _us_to_dt(microseconds: int) -> datetime:
    return _EPOCH + timedelta(microseconds=microseconds)


def _validate_label(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TemporalIntegrityError(f"Field '{field_name}' must be a non-empty string.")
    return value.strip()


def _serialize_payload(payload: Any) -> tuple[dict[str, Any], str]:
    if not isinstance(payload, Mapping):
        raise TemporalIntegrityError("Field 'payload' must be a mapping.")
    normalized = dict(payload)
    try:
        encoded = json.dumps(normalized, allow_nan=False, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise TemporalIntegrityError(f"Field 'payload' must be JSON-serializable: {exc}") from exc
    return normalized, encoded


@dataclass(frozen=True, slots=True)
class TemporalRecord:
    """Immutable record with mandatory occurrence (ts) and availability (available_at) times."""

    source: str
    symbol: str
    ts: datetime
    available_at: datetime
    payload: dict[str, Any]
    captured_at: datetime | None = None

    def __post_init__(self) -> None:
        norm_source = _validate_label(self.source, field_name="source")
        norm_symbol = _validate_label(self.symbol, field_name="symbol")
        norm_ts = parse_utc_timestamp(self.ts, field_name="ts")
        norm_avail = parse_utc_timestamp(self.available_at, field_name="available_at")
        if norm_avail < norm_ts:
            raise TemporalIntegrityError(
                f"Causal violation for ({norm_source}, {norm_symbol}): "
                f"available_at ({norm_avail.isoformat()}) < ts ({norm_ts.isoformat()})."
            )
        norm_captured = (
            parse_utc_timestamp(self.captured_at, field_name="captured_at")
            if self.captured_at is not None
            else None
        )
        norm_payload, _ = _serialize_payload(self.payload)

        object.__setattr__(self, "source", norm_source)
        object.__setattr__(self, "symbol", norm_symbol)
        object.__setattr__(self, "ts", norm_ts)
        object.__setattr__(self, "available_at", norm_avail)
        object.__setattr__(self, "captured_at", norm_captured)
        object.__setattr__(self, "payload", norm_payload)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Self:
        """Build and validate a TemporalRecord from a mapping."""
        if not isinstance(data, Mapping):
            raise TemporalIntegrityError("Record mapping must be a Mapping instance.")
        for required_key in ("source", "symbol", "ts", "available_at", "payload"):
            if required_key not in data:
                raise TemporalIntegrityError(f"Missing required field {required_key!r}.")
        return cls(
            source=data["source"],
            symbol=data["symbol"],
            ts=data["ts"],
            available_at=data["available_at"],
            payload=data["payload"],
            captured_at=data.get("captured_at"),
        )


@dataclass(frozen=True, slots=True)
class TimeGap:
    """Detected discontinuity in expected regular timestamps."""

    source: str
    symbol: str
    start: datetime
    end: datetime
    expected_interval: timedelta
    missing_timestamps: tuple[datetime, ...]

    @property
    def missing_count(self) -> int:
        """Number of missing expected timestamps in this gap."""
        return len(self.missing_timestamps)


def _validate_duplicate_policy(policy: DuplicatePolicy) -> DuplicatePolicy:
    if policy not in _VALID_DUPLICATE_POLICIES:
        raise ValueError(
            f"Unsupported duplicate policy {policy!r}; expected one of "
            f"{sorted(_VALID_DUPLICATE_POLICIES)}."
        )
    return policy


def _validate_interval(interval: timedelta) -> int:
    if not isinstance(interval, timedelta) or interval <= timedelta(0):
        raise ValueError("expected_interval must be a positive timedelta.")
    return _td_to_us(interval)


class TemporalStore:
    """SQLite-backed temporal store enforcing UTC timestamps and anti-lookahead semantics."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._is_memory = str(db_path) == ":memory:"
        if self._is_memory:
            target = ":memory:"
            self.db_path: Path | None = None
        else:
            resolved = Path(db_path)
            resolved.parent.mkdir(parents=True, exist_ok=True)
            target = str(resolved)
            self.db_path = resolved

        self._conn = sqlite3.connect(target)
        self._conn.row_factory = sqlite3.Row
        self._closed = False
        self._init_schema()

    def __enter__(self) -> Self:
        self._ensure_open()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        if not self._closed:
            self._conn.close()
            self._closed = True

    def _ensure_open(self) -> sqlite3.Connection:
        if self._closed:
            raise TemporalStoreError("TemporalStore connection is closed.")
        return self._conn

    def _init_schema(self) -> None:
        conn = self._ensure_open()
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL CHECK (length(trim(source)) > 0),
                symbol TEXT NOT NULL CHECK (length(trim(symbol)) > 0),
                ts TEXT NOT NULL,
                ts_us INTEGER NOT NULL,
                available_at TEXT NOT NULL,
                available_at_us INTEGER NOT NULL,
                captured_at TEXT,
                captured_at_us INTEGER,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (source, symbol, ts_us),
                CHECK (available_at_us >= ts_us)
            );

            CREATE INDEX IF NOT EXISTS idx_records_as_of
                ON records (source, symbol, available_at_us, ts_us);

            CREATE INDEX IF NOT EXISTS idx_records_ts
                ON records (source, symbol, ts_us);
            """
        )

    def insert(
        self,
        record: TemporalRecord | Mapping[str, Any] | None = None,
        *,
        source: str | None = None,
        symbol: str | None = None,
        ts: TimestampLike | None = None,
        available_at: TimestampLike | None = None,
        payload: Mapping[str, Any] | None = None,
        captured_at: TimestampLike | None = None,
        on_duplicate: DuplicatePolicy = "raise",
    ) -> bool:
        """Insert a single temporal record, validating timestamps and duplicate policy."""
        _validate_duplicate_policy(on_duplicate)
        normalized = self._coerce_record(
            record=record,
            source=source,
            symbol=symbol,
            ts=ts,
            available_at=available_at,
            payload=payload,
            captured_at=captured_at,
        )
        conn = self._ensure_open()
        with conn:
            return self._insert_one_in_tx(conn, normalized, on_duplicate=on_duplicate)

    def insert_many(
        self,
        records: Iterable[TemporalRecord | Mapping[str, Any]],
        *,
        on_duplicate: DuplicatePolicy = "raise",
        expected_interval: timedelta | None = None,
        allow_gaps: bool = True,
    ) -> int:
        """Atomically insert a batch of records, optionally enforcing continuity."""
        _validate_duplicate_policy(on_duplicate)
        if expected_interval is not None:
            _validate_interval(expected_interval)

        normalized = [
            rec if isinstance(rec, TemporalRecord) else TemporalRecord.from_mapping(rec)
            for rec in records
        ]
        if not normalized:
            return 0

        conn = self._ensure_open()
        affected = 0
        touched_series: set[tuple[str, str]] = set()
        with conn:
            for rec in normalized:
                if self._insert_one_in_tx(conn, rec, on_duplicate=on_duplicate):
                    affected += 1
                touched_series.add((rec.source, rec.symbol))

            if expected_interval is not None and not allow_gaps:
                for src, sym in sorted(touched_series):
                    gaps = self._detect_gaps_in_tx(conn, src, sym, expected_interval)
                    if gaps:
                        raise DiscontinuityError(self._format_gap_error(src, sym, gaps))
        return affected

    def query_as_of(
        self,
        source: str,
        symbol: str,
        as_of: TimestampLike,
        *,
        start: TimestampLike | None = None,
        end: TimestampLike | None = None,
        limit: int | None = None,
    ) -> list[TemporalRecord]:
        """Return records ordered by ts where available_at <= as_of (anti-lookahead)."""
        norm_source = _validate_label(source, field_name="source")
        norm_symbol = _validate_label(symbol, field_name="symbol")
        as_of_dt = parse_utc_timestamp(as_of, field_name="as_of")
        start_dt = parse_utc_timestamp(start, field_name="start") if start is not None else None
        end_dt = parse_utc_timestamp(end, field_name="end") if end is not None else None
        if start_dt is not None and end_dt is not None and start_dt > end_dt:
            raise ValueError("start must be less than or equal to end.")
        if limit is not None and limit < 0:
            raise ValueError("limit must be non-negative.")

        clauses = ["source = ?", "symbol = ?", "available_at_us <= ?"]
        params: list[Any] = [norm_source, norm_symbol, _dt_to_us(as_of_dt)]
        if start_dt is not None:
            clauses.append("ts_us >= ?")
            params.append(_dt_to_us(start_dt))
        if end_dt is not None:
            clauses.append("ts_us <= ?")
            params.append(_dt_to_us(end_dt))

        sql = (
            "SELECT source, symbol, ts_us, available_at_us, captured_at_us, payload_json "
            f"FROM records WHERE {' AND '.join(clauses)} ORDER BY ts_us ASC"
        )
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)

        rows = self._ensure_open().execute(sql, params).fetchall()
        results = [self._row_to_record(row) for row in rows]
        for rec in results:
            if rec.available_at > as_of_dt:
                raise TemporalIntegrityError(
                    "Anti-lookahead invariant violated on query result."
                )
        return results

    def latest_as_of(
        self,
        source: str,
        symbol: str,
        as_of: TimestampLike,
    ) -> TemporalRecord | None:
        """Return the latest record by ts whose available_at <= as_of, or None."""
        norm_source = _validate_label(source, field_name="source")
        norm_symbol = _validate_label(symbol, field_name="symbol")
        as_of_dt = parse_utc_timestamp(as_of, field_name="as_of")

        row = (
            self._ensure_open()
            .execute(
                """
                SELECT source, symbol, ts_us, available_at_us, captured_at_us, payload_json
                FROM records
                WHERE source = ? AND symbol = ? AND available_at_us <= ?
                ORDER BY ts_us DESC
                LIMIT 1
                """,
                (norm_source, norm_symbol, _dt_to_us(as_of_dt)),
            )
            .fetchone()
        )
        return self._row_to_record(row) if row is not None else None

    def detect_gaps(
        self,
        source: str,
        symbol: str,
        expected_interval: timedelta,
        *,
        start: TimestampLike | None = None,
        end: TimestampLike | None = None,
    ) -> list[TimeGap]:
        """Detect missing expected intervals for (source, symbol)."""
        norm_source = _validate_label(source, field_name="source")
        norm_symbol = _validate_label(symbol, field_name="symbol")
        _validate_interval(expected_interval)
        start_us = (
            _dt_to_us(parse_utc_timestamp(start, field_name="start"))
            if start is not None
            else None
        )
        end_us = (
            _dt_to_us(parse_utc_timestamp(end, field_name="end"))
            if end is not None
            else None
        )
        if start_us is not None and end_us is not None and start_us > end_us:
            raise ValueError("start must be less than or equal to end.")

        conn = self._ensure_open()
        return self._detect_gaps_in_tx(
            conn,
            norm_source,
            norm_symbol,
            expected_interval,
            start_us=start_us,
            end_us=end_us,
        )

    def validate_continuity(
        self,
        source: str,
        symbol: str,
        expected_interval: timedelta,
        *,
        start: TimestampLike | None = None,
        end: TimestampLike | None = None,
    ) -> None:
        """Raise DiscontinuityError if any gap exists for (source, symbol)."""
        gaps = self.detect_gaps(source, symbol, expected_interval, start=start, end=end)
        if gaps:
            raise DiscontinuityError(self._format_gap_error(source, symbol, gaps))

    def count(self, source: str | None = None, symbol: str | None = None) -> int:
        """Count stored records, optionally filtered by source and/or symbol."""
        clauses: list[str] = []
        params: list[Any] = []
        if source is not None:
            clauses.append("source = ?")
            params.append(_validate_label(source, field_name="source"))
        if symbol is not None:
            clauses.append("symbol = ?")
            params.append(_validate_label(symbol, field_name="symbol"))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        row = (
            self._ensure_open()
            .execute(f"SELECT COUNT(*) AS n FROM records{where}", params)
            .fetchone()
        )
        return int(row["n"])

    @staticmethod
    def _coerce_record(
        *,
        record: TemporalRecord | Mapping[str, Any] | None,
        source: str | None,
        symbol: str | None,
        ts: TimestampLike | None,
        available_at: TimestampLike | None,
        payload: Mapping[str, Any] | None,
        captured_at: TimestampLike | None,
    ) -> TemporalRecord:
        if record is not None:
            if any(v is not None for v in (source, symbol, ts, available_at, payload, captured_at)):
                raise ValueError("Pass either 'record' or individual fields, not both.")
            if isinstance(record, TemporalRecord):
                return record
            return TemporalRecord.from_mapping(record)

        if ts is None:
            raise TemporalIntegrityError("Field 'ts' is required.")
        if available_at is None:
            raise TemporalIntegrityError("Field 'available_at' is required.")
        if payload is None:
            raise TemporalIntegrityError("Field 'payload' is required.")
        if source is None:
            raise TemporalIntegrityError("Field 'source' is required.")
        if symbol is None:
            raise TemporalIntegrityError("Field 'symbol' is required.")

        return TemporalRecord(
            source=source,
            symbol=symbol,
            ts=ts,  # type: ignore[arg-type]
            available_at=available_at,  # type: ignore[arg-type]
            payload=dict(payload) if isinstance(payload, Mapping) else payload,
            captured_at=captured_at,  # type: ignore[arg-type]
        )

    @staticmethod
    def _insert_one_in_tx(
        conn: sqlite3.Connection,
        record: TemporalRecord,
        *,
        on_duplicate: DuplicatePolicy,
    ) -> bool:
        _, payload_json = _serialize_payload(record.payload)
        ts_us = _dt_to_us(record.ts)
        avail_us = _dt_to_us(record.available_at)
        captured_iso = record.captured_at.isoformat() if record.captured_at is not None else None
        captured_us = _dt_to_us(record.captured_at) if record.captured_at is not None else None
        created_iso = datetime.now(UTC).isoformat()

        params = (
            record.source,
            record.symbol,
            record.ts.isoformat(),
            ts_us,
            record.available_at.isoformat(),
            avail_us,
            captured_iso,
            captured_us,
            payload_json,
            created_iso,
        )

        if on_duplicate == "replace":
            conn.execute(
                """
                INSERT INTO records (
                    source, symbol, ts, ts_us, available_at, available_at_us,
                    captured_at, captured_at_us, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source, symbol, ts_us) DO UPDATE SET
                    available_at = excluded.available_at,
                    available_at_us = excluded.available_at_us,
                    captured_at = excluded.captured_at,
                    captured_at_us = excluded.captured_at_us,
                    payload_json = excluded.payload_json,
                    created_at = excluded.created_at
                """,
                params,
            )
            return True

        if on_duplicate == "ignore":
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO records (
                    source, symbol, ts, ts_us, available_at, available_at_us,
                    captured_at, captured_at_us, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                params,
            )
            return cur.rowcount > 0

        try:
            conn.execute(
                """
                INSERT INTO records (
                    source, symbol, ts, ts_us, available_at, available_at_us,
                    captured_at, captured_at_us, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                params,
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateRecordError(
                f"Duplicate record for ({record.source}, {record.symbol}, {record.ts.isoformat()})."
            ) from exc
        return True

    @staticmethod
    def _detect_gaps_in_tx(
        conn: sqlite3.Connection,
        source: str,
        symbol: str,
        expected_interval: timedelta,
        *,
        start_us: int | None = None,
        end_us: int | None = None,
    ) -> list[TimeGap]:
        interval_us = _validate_interval(expected_interval)
        clauses = ["source = ?", "symbol = ?"]
        params: list[Any] = [source, symbol]
        if start_us is not None:
            clauses.append("ts_us >= ?")
            params.append(start_us)
        if end_us is not None:
            clauses.append("ts_us <= ?")
            params.append(end_us)

        rows = conn.execute(
            f"SELECT ts_us FROM records WHERE {' AND '.join(clauses)} ORDER BY ts_us ASC",
            params,
        ).fetchall()
        timestamps = [int(row["ts_us"]) for row in rows]

        if not timestamps:
            if start_us is not None and end_us is not None:
                missing = tuple(_us_to_dt(t) for t in range(start_us, end_us + 1, interval_us))
                if missing:
                    return [
                        TimeGap(
                            source=source,
                            symbol=symbol,
                            start=_us_to_dt(start_us),
                            end=_us_to_dt(end_us + interval_us),
                            expected_interval=expected_interval,
                            missing_timestamps=missing,
                        )
                    ]
            return []

        gaps: list[TimeGap] = []
        if start_us is not None and timestamps[0] - start_us >= interval_us:
            missing = tuple(_us_to_dt(t) for t in range(start_us, timestamps[0], interval_us))
            gaps.append(
                TimeGap(
                    source=source,
                    symbol=symbol,
                    start=_us_to_dt(start_us),
                    end=_us_to_dt(timestamps[0]),
                    expected_interval=expected_interval,
                    missing_timestamps=missing,
                )
            )

        for prev_us, next_us in itertools.pairwise(timestamps):
            if next_us - prev_us > interval_us:
                first_missing = prev_us + interval_us
                missing = tuple(_us_to_dt(t) for t in range(first_missing, next_us, interval_us))
                gaps.append(
                    TimeGap(
                        source=source,
                        symbol=symbol,
                        start=_us_to_dt(first_missing),
                        end=_us_to_dt(next_us),
                        expected_interval=expected_interval,
                        missing_timestamps=missing,
                    )
                )

        if end_us is not None and timestamps[-1] + interval_us <= end_us:
            first_missing = timestamps[-1] + interval_us
            missing = tuple(_us_to_dt(t) for t in range(first_missing, end_us + 1, interval_us))
            gaps.append(
                TimeGap(
                    source=source,
                    symbol=symbol,
                    start=_us_to_dt(first_missing),
                    end=_us_to_dt(end_us + interval_us),
                    expected_interval=expected_interval,
                    missing_timestamps=missing,
                )
            )

        return gaps

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> TemporalRecord:
        captured_us = row["captured_at_us"]
        return TemporalRecord(
            source=row["source"],
            symbol=row["symbol"],
            ts=_us_to_dt(int(row["ts_us"])),
            available_at=_us_to_dt(int(row["available_at_us"])),
            payload=json.loads(row["payload_json"]),
            captured_at=_us_to_dt(int(captured_us)) if captured_us is not None else None,
        )

    @staticmethod
    def _format_gap_error(source: str, symbol: str, gaps: list[TimeGap]) -> str:
        total_missing = sum(gap.missing_count for gap in gaps)
        first = gaps[0]
        return (
            f"Detected {len(gaps)} temporal gap(s) ({total_missing} missing point(s)) for "
            f"({source}, {symbol}); first gap starts at {first.start.isoformat()}."
        )
