"""Safety guard enforcing strict dry-run, 1x spot-only, and no-secrets config rules."""

from __future__ import annotations

import ipaddress
import json
from pathlib import Path
from typing import Any


_EXCHANGE_SECRET_KEYS = (
    "key",
    "api_key",
    "apiKey",
    "secret",
    "password",
    "uid",
    "account_id",
    "accountId",
    "wallet_address",
    "walletAddress",
    "private_key",
    "privateKey",
)

_CCXT_SECTIONS = ("ccxt_config", "ccxt_sync_config", "ccxt_async_config")

_CCXT_SECRET_KEYS = (
    "apiKey",
    "api_key",
    "secret",
    "uid",
    "accountId",
    "account_id",
    "login",
    "password",
    "twofa",
    "privateKey",
    "private_key",
    "walletAddress",
    "wallet_address",
    "token",
)


class DryRunViolationError(ValueError):
    """Raised when a configuration violates dry-run or non-leveraged safety rules."""


def _validate_dry_run_flag(config_data: dict[str, Any]) -> None:
    if "dry_run" not in config_data:
        raise DryRunViolationError("Configuration must explicitly set 'dry_run': true.")
    dry_run = config_data["dry_run"]
    if type(dry_run) is not bool or dry_run is not True:
        raise DryRunViolationError(
            f"Safety violation: 'dry_run' must be boolean true, got {dry_run!r}."
        )


def _validate_leverage_value(value: Any, field_name: str) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != 1:
        raise DryRunViolationError(
            f"Safety violation: '{field_name}' must be 1 (1x spot only), got {value!r}."
        )


def _validate_spot_1x(config_data: dict[str, Any]) -> None:
    trading_mode = config_data.get("trading_mode")
    if not isinstance(trading_mode, str) or trading_mode != "spot":
        raise DryRunViolationError(
            f"Safety violation: 'trading_mode' must be 'spot', got {trading_mode!r}."
        )

    margin_mode = config_data.get("margin_mode")
    if margin_mode is not None and margin_mode != "":
        raise DryRunViolationError(
            f"Safety violation: 'margin_mode' must be empty for spot, got {margin_mode!r}."
        )

    _validate_leverage_value(config_data.get("leverage"), "leverage")

    exchange = config_data.get("exchange")
    if not isinstance(exchange, dict):
        return

    _validate_leverage_value(exchange.get("leverage"), "exchange.leverage")
    for section in _CCXT_SECTIONS:
        ccxt_cfg = exchange.get(section)
        if not isinstance(ccxt_cfg, dict):
            continue
        options = ccxt_cfg.get("options")
        if isinstance(options, dict) and "defaultType" in options:
            default_type = options["defaultType"]
            if default_type != "spot":
                raise DryRunViolationError(
                    f"Safety violation: 'exchange.{section}.options.defaultType' "
                    f"must be 'spot', got {default_type!r}."
                )


def _assert_empty_credential(value: Any, dotted_key: str) -> None:
    if value is not None and value != "":
        raise DryRunViolationError(
            f"Safety violation: '{dotted_key}' must be empty in versioned config; "
            "inject secrets via environment variables."
        )


def _validate_no_secrets(config_data: dict[str, Any]) -> None:
    exchange = config_data.get("exchange")
    if isinstance(exchange, dict):
        for key in _EXCHANGE_SECRET_KEYS:
            _assert_empty_credential(exchange.get(key), f"exchange.{key}")

        for section in _CCXT_SECTIONS:
            ccxt_cfg = exchange.get(section)
            if isinstance(ccxt_cfg, dict):
                for key in _CCXT_SECRET_KEYS:
                    _assert_empty_credential(ccxt_cfg.get(key), f"exchange.{section}.{key}")

    telegram = config_data.get("telegram")
    if isinstance(telegram, dict):
        for key in ("token", "chat_id"):
            _assert_empty_credential(telegram.get(key), f"telegram.{key}")


def _validate_api_server(config_data: dict[str, Any]) -> None:
    api_server = config_data.get("api_server")
    if api_server is None:
        return
    if not isinstance(api_server, dict):
        raise DryRunViolationError("Safety violation: 'api_server' must be a JSON object.")

    if not api_server.get("enabled", False):
        return

    host = api_server.get("listen_ip_address")
    if not isinstance(host, str) or not host.strip():
        raise DryRunViolationError(
            "Safety violation: 'api_server.listen_ip_address' must be a loopback address "
            "when api_server is enabled."
        )

    normalized = host.strip().lower()
    if normalized == "localhost":
        return

    try:
        ip = ipaddress.ip_address(normalized)
    except ValueError as exc:
        raise DryRunViolationError(
            f"Safety violation: invalid 'api_server.listen_ip_address': {host!r}."
        ) from exc

    if not ip.is_loopback:
        raise DryRunViolationError(
            f"Safety violation: 'api_server.listen_ip_address' ({host!r}) "
            "must be loopback-only when api_server is enabled."
        )


def validate_dryrun_config(config_data: dict[str, Any]) -> None:
    """Validate that a Freqtrade config enforces dry-run, 1x spot, no secrets, and loopback API."""
    if not isinstance(config_data, dict):
        raise DryRunViolationError("Configuration must be a JSON object.")

    _validate_dry_run_flag(config_data)
    _validate_spot_1x(config_data)
    _validate_no_secrets(config_data)
    _validate_api_server(config_data)


def validate_dryrun_config_file(path: str | Path) -> dict[str, Any]:
    """Load a JSON config file and validate it against all dry-run safety rules."""
    config_path = Path(path)
    raw_text = config_path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise DryRunViolationError(f"Invalid JSON in config file '{config_path}': {exc}") from exc

    validate_dryrun_config(data)
    return data
