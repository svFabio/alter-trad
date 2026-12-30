from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.run_collectors import run_all_collectors
from store import TemporalStore


class TestRunCollectors(unittest.TestCase):
    def test_retries_transient_error_and_logs_structured_outcomes(self) -> None:
        attempts = {"flaky": 0}
        sleeps: list[float] = []

        def flaky_collector(_store: TemporalStore) -> int:
            attempts["flaky"] += 1
            if attempts["flaky"] < 2:
                raise RuntimeError("temporary timeout")
            return 3

        def broken_collector(_store: TemporalStore) -> int:
            raise ConnectionError("upstream down")

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "runs.jsonl"
            with TemporalStore(":memory:") as store:
                outcomes = run_all_collectors(
                    store,
                    collectors={"flaky": flaky_collector, "broken": broken_collector},
                    max_retries=2,
                    retry_backoff_seconds=0.5,
                    sleep_fn=sleeps.append,
                    log_file=log_path,
                )

            self.assertEqual([o.status for o in outcomes], ["ok", "failed"])
            self.assertEqual(outcomes[0].inserted, 3)
            self.assertEqual(outcomes[0].attempts, 2)
            self.assertEqual(outcomes[1].attempts, 3)
            self.assertIn("ConnectionError", outcomes[1].error or "")
            self.assertEqual(sleeps, [0.5, 0.5, 1.0])

            lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[1]["status"], "failed")
