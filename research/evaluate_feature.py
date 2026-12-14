"""CLI smoke entrypoint and feature evaluation runner for the research bench."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

import numpy as np
import pandas as pd

from research.walk_forward import ExperimentVerdict, evaluate_feature_hypothesis


def run_smoke_check() -> ExperimentVerdict:
    """Run a deterministic synthetic smoke test verifying bench mechanics end-to-end."""
    rng = np.random.default_rng(42)
    n = 400
    noise = rng.normal(0.0, 0.002, size=n)
    close_vals = 100.0 * np.exp(np.cumsum(noise))
    close = pd.Series(close_vals)
    # Zero-predictive-power noise signal must be REJECTED out-of-sample
    signal = pd.Series(rng.choice([-1.0, 1.0], size=n))
    return evaluate_feature_hypothesis(
        feature_name="smoke_random_noise",
        close=close,
        signal=signal,
        horizons=(1, 4),
    )


def main(argv: list[str] | None = None) -> int:
    """Run research bench smoke check or print evaluation summary."""
    parser = argparse.ArgumentParser(description="alter-trad research feature evaluation bench.")
    parser.add_argument(
        "--smoke",
        action="store_true",
        default=True,
        help="Run built-in deterministic smoke test (default).",
    )
    parser.parse_args(argv)

    verdict = run_smoke_check()
    print(json.dumps(asdict(verdict), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
