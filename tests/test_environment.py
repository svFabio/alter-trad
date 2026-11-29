"""Smoke tests verifying the alter-trad Freqtrade runtime environment."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import talib

import freqtrade


def test_python_version_is_312_or_newer() -> None:
    """Ensure the active interpreter satisfies the Python >= 3.12 requirement."""
    assert sys.version_info >= (3, 12)


def test_core_dependencies_importable() -> None:
    """Ensure Freqtrade and TA-Lib are installed and expose non-empty versions."""
    assert freqtrade.__version__
    assert talib.__version__


def test_freqtrade_cli_version_reports_installed_version() -> None:
    """Verify the freqtrade CLI --version entrypoint runs and prints the version."""
    freqtrade_bin = Path(sys.executable).parent / "freqtrade"
    cmd = (
        [str(freqtrade_bin), "--version"]
        if freqtrade_bin.exists()
        else [sys.executable, "-m", "freqtrade", "--version"]
    )
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    combined = f"{result.stdout}\n{result.stderr}"
    assert freqtrade.__version__ in combined
