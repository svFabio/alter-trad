"""Telegram operational configuration builder reading credentials strictly from env."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from env_loader import redact_value, require_env


DEFAULT_NOTIFICATION_SETTINGS: dict[str, str] = {
    "status": "silent",
    "warning": "on",
    "startup": "on",
    "entry": "on",
    "entry_fill": "on",
    "entry_cancel": "on",
    "exit": "on",
    "exit_fill": "on",
    "exit_cancel": "on",
    "protection_trigger": "on",
    "protection_trigger_global": "on",
    "show_candle": "off",
}


def build_telegram_config(
    *,
    environ: Mapping[str, str] | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """Build Freqtrade `telegram` config dict reading TELEGRAM_TOKEN and TELEGRAM_CHAT_ID."""
    if not enabled:
        return {"enabled": False, "token": "", "chat_id": ""}

    creds = require_env(["TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID"], environ=environ)
    return {
        "enabled": True,
        "token": creds["TELEGRAM_TOKEN"],
        "chat_id": creds["TELEGRAM_CHAT_ID"],
        "notification_settings": dict(DEFAULT_NOTIFICATION_SETTINGS),
        "reload": True,
        "balance_dust_level": 0.01,
    }


def apply_telegram_from_env(
    base_config: Mapping[str, Any],
    *,
    environ: Mapping[str, str] | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """Return a copy of `base_config` with `telegram` populated from environment variables."""
    updated = deepcopy(dict(base_config))
    updated["telegram"] = build_telegram_config(environ=environ, enabled=enabled)
    return updated


def redact_telegram_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return a safe copy of `telegram` config with token redacted for logging."""
    tg = dict(config.get("telegram", config))
    if "token" in tg:
        tg["token"] = redact_value(str(tg["token"]))
    return tg
