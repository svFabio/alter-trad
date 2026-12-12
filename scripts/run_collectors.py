#!/usr/bin/env python3
"""Periodic collector runner with retries, structured failure logging, and zero silent drops."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from collectors.bybit_funding import collect_bybit_funding
from collectors.fear_and_greed import collect_fear_and_greed
from collectors.gdelt_tone import collect_gdelt_tone
from collectors.reddit_collector import collect_reddit_posts
from env_loader import load_env
from store import TemporalStore


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CollectorOutcome:
    """Structured execution outcome for a single collector."""

    name: str
    status: str  # "ok" | "failed" | "skipped"
    inserted: int
    attempts: int
    duration_ms: float
    error: str | None = None
    timestamp_utc: str = ""


CollectorFn = Callable[[TemporalStore], int]


def _run_with_retries(
    name: str,
    fn: CollectorFn,
    store: TemporalStore,
    *,
    max_retries: int,
    retry_backoff_seconds: float,
    sleep_fn: Callable[[float], None],
) -> CollectorOutcome:
    started = time.perf_counter()
    last_error: str | None = None

    for attempt in range(1, max_retries + 2):
        try:
            inserted = fn(store)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            return CollectorOutcome(
                name=name,
                status="ok",
                inserted=inserted,
                attempts=attempt,
                duration_ms=round(elapsed_ms, 2),
                timestamp_utc=datetime.now(UTC).isoformat(),
            )
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "Collector %s failed on attempt %d/%d: %s",
                name,
                attempt,
                max_retries + 1,
                last_error,
            )
            if attempt <= max_retries and retry_backoff_seconds > 0:
                sleep_fn(retry_backoff_seconds * attempt)

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return CollectorOutcome(
        name=name,
        status="failed",
        inserted=0,
        attempts=max_retries + 1,
        duration_ms=round(elapsed_ms, 2),
        error=last_error,
        timestamp_utc=datetime.now(UTC).isoformat(),
    )


def run_all_collectors(
    store: TemporalStore,
    *,
    collectors: Mapping[str, CollectorFn] | None = None,
    environ: Mapping[str, str] | None = None,
    max_retries: int = 2,
    retry_backoff_seconds: float = 2.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    log_file: Path | None = None,
) -> list[CollectorOutcome]:
    """Run all configured collectors independently and persist structured run logs."""
    env = os.environ if environ is None else environ
    active: dict[str, CollectorFn]
    if collectors is not None:
        active = dict(collectors)
    else:
        active = {
            "fear_and_greed": lambda st: collect_fear_and_greed(st, limit=7),
            "bybit_funding": lambda st: collect_bybit_funding(st),
            "gdelt_tone": lambda st: collect_gdelt_tone(st),
        }
        has_reddit = bool(
            env.get("REDDIT_CLIENT_ID", "").strip()
            and env.get("REDDIT_CLIENT_SECRET", "").strip()
        )
        if has_reddit:
            active["reddit_posts"] = lambda st: collect_reddit_posts(st, environ=env)

    outcomes: list[CollectorOutcome] = []
    for name, fn in active.items():
        outcomes.append(
            _run_with_retries(
                name,
                fn,
                store,
                max_retries=max_retries,
                retry_backoff_seconds=retry_backoff_seconds,
                sleep_fn=sleep_fn,
            )
        )

    if collectors is None and "reddit_posts" not in active:
        outcomes.append(
            CollectorOutcome(
                name="reddit_posts",
                status="skipped",
                inserted=0,
                attempts=0,
                duration_ms=0.0,
                error="Missing REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET in environment",
                timestamp_utc=datetime.now(UTC).isoformat(),
            )
        )

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8") as fh:
            for item in outcomes:
                fh.write(json.dumps(asdict(item), sort_keys=True) + "\n")

    return outcomes


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for scheduled collector runs."""
    parser = argparse.ArgumentParser(description="Run alter-trad alternative data collectors.")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("user_data/altertrad_store.sqlite"),
        help="Path to SQLite TemporalStore database.",
    )
    parser.add_argument(
        "--log-file",
        type=Path,
        default=Path("user_data/logs/collectors_runs.jsonl"),
        help="Path to structured JSONL run log.",
    )
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--max-retries", type=int, default=2)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    load_env(args.env_file)

    with TemporalStore(args.db) as store:
        outcomes = run_all_collectors(
            store,
            max_retries=args.max_retries,
            log_file=args.log_file,
        )

    for outcome in outcomes:
        print(json.dumps(asdict(outcome), sort_keys=True))

    failed = [o for o in outcomes if o.status == "failed"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
