from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from dryrun_guard import (
    DryRunViolationError,
    validate_dryrun_config,
    validate_dryrun_config_file,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
BYBIT_DRYRUN_CONFIG_PATH = REPO_ROOT / "config" / "config_bybit_dryrun.json"


def _make_valid_config() -> dict[str, Any]:
    return {
        "dry_run": True,
        "trading_mode": "spot",
        "margin_mode": "",
        "exchange": {
            "name": "bybit",
            "key": "",
            "secret": "",
            "ccxt_config": {},
            "ccxt_async_config": {},
            "pair_whitelist": ["BTC/USDT", "ETH/USDT"],
            "pair_blacklist": [],
        },
        "api_server": {
            "enabled": False,
            "listen_ip_address": "127.0.0.1",
            "listen_port": 8080,
        },
    }


class TestBybitDryrunConfigFile:
    def test_config_file_exists_and_is_valid_json(self) -> None:
        assert BYBIT_DRYRUN_CONFIG_PATH.is_file(), (
            f"Expected config file at {BYBIT_DRYRUN_CONFIG_PATH}"
        )
        data = json.loads(BYBIT_DRYRUN_CONFIG_PATH.read_text(encoding="utf-8"))
        assert isinstance(data, dict)

    def test_config_enforces_bybit_spot_dryrun_and_no_secrets(self) -> None:
        data = json.loads(BYBIT_DRYRUN_CONFIG_PATH.read_text(encoding="utf-8"))

        assert data.get("dry_run") is True
        assert data.get("trading_mode") == "spot"
        assert data.get("margin_mode", "") == ""
        assert data.get("leverage", 1) == 1

        exchange = data["exchange"]
        assert exchange["name"] == "bybit"
        assert exchange.get("key", "") == ""
        assert exchange.get("api_key", "") == ""
        assert exchange.get("secret", "") == ""
        assert exchange.get("password", "") == ""
        assert all(":" not in pair for pair in exchange.get("pair_whitelist", []))

        api_server = data["api_server"]
        assert api_server["enabled"] is False
        assert api_server["listen_ip_address"] == "127.0.0.1"
        assert api_server.get("password", "") == ""

        telegram = data.get("telegram", {})
        assert telegram.get("enabled", False) is False
        assert telegram.get("token", "") == ""
        assert telegram.get("chat_id", "") == ""

    def test_config_passes_dryrun_guard_file_validation(self) -> None:
        validate_dryrun_config_file(BYBIT_DRYRUN_CONFIG_PATH)

    def test_config_passes_freqtrade_schema_if_available(self) -> None:
        config_validation = pytest.importorskip("freqtrade.configuration.config_validation")

        data = json.loads(BYBIT_DRYRUN_CONFIG_PATH.read_text(encoding="utf-8"))
        validated = config_validation.validate_config_schema(deepcopy(data))
        assert validated["dry_run"] is True
        assert validated["exchange"]["name"] == "bybit"


class TestDryRunGuard:
    def test_exception_inherits_from_value_error(self) -> None:
        assert issubclass(DryRunViolationError, ValueError)

    def test_valid_spot_dryrun_config_passes(self) -> None:
        validate_dryrun_config(_make_valid_config())

    @pytest.mark.parametrize(
        "bad_dry_run",
        [False, None, 0, 1, "true", "True", "yes", [True], {"enabled": True}],
    )
    def test_rejects_false_or_non_bool_dry_run(self, bad_dry_run: Any) -> None:
        cfg = _make_valid_config()
        cfg["dry_run"] = bad_dry_run
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    def test_rejects_missing_dry_run(self) -> None:
        cfg = _make_valid_config()
        del cfg["dry_run"]
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize("bad_mode", ["futures", "margin", "", None, 123])
    def test_rejects_non_spot_trading_mode(self, bad_mode: Any) -> None:
        cfg = _make_valid_config()
        cfg["trading_mode"] = bad_mode
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    def test_rejects_missing_trading_mode(self) -> None:
        cfg = _make_valid_config()
        del cfg["trading_mode"]
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize("bad_margin_mode", ["isolated", "cross", "unified"])
    def test_rejects_leveraged_margin_mode(self, bad_margin_mode: str) -> None:
        cfg = _make_valid_config()
        cfg["margin_mode"] = bad_margin_mode
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize("bad_leverage", [2, 3, 1.5, 10, 0, -1, True, "2"])
    def test_rejects_leverage_other_than_1x(self, bad_leverage: Any) -> None:
        cfg = _make_valid_config()
        cfg["leverage"] = bad_leverage
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

        cfg_exchange = _make_valid_config()
        cfg_exchange["exchange"]["leverage"] = bad_leverage
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg_exchange)

    def test_allows_explicit_1x_leverage(self) -> None:
        cfg = _make_valid_config()
        cfg["leverage"] = 1
        validate_dryrun_config(cfg)

    @pytest.mark.parametrize("bad_default_type", ["swap", "future", "futures", "margin"])
    def test_rejects_non_spot_ccxt_default_type(self, bad_default_type: str) -> None:
        cfg = _make_valid_config()
        cfg["exchange"]["ccxt_config"] = {"options": {"defaultType": bad_default_type}}
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("key", "real_or_populated_key"),
            ("api_key", "real_or_populated_api_key"),
            ("apiKey", "real_or_populated_apiKey"),
            ("secret", "real_or_populated_secret"),
            ("password", "exchange_password"),
            ("private_key", "0xdeadbeef"),
            ("wallet_address", "0x1234"),
        ],
    )
    def test_rejects_populated_exchange_credentials(self, field: str, value: str) -> None:
        cfg = _make_valid_config()
        cfg["exchange"][field] = value
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    def test_rejects_populated_ccxt_nested_credentials(self) -> None:
        cfg = _make_valid_config()
        cfg["exchange"]["ccxt_async_config"] = {"secret": "leaked-secret"}
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("token", "123456:telegram-bot-token"),
            ("chat_id", "987654321"),
        ],
    )
    def test_rejects_populated_telegram_credentials(self, field: str, value: str) -> None:
        cfg = _make_valid_config()
        cfg["telegram"] = {"enabled": False, "token": "", "chat_id": ""}
        cfg["telegram"][field] = value
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("username", "admin"),
            ("password", "SuperSecretPassword"),
            ("ws_token", "ws-secret-token"),
            ("jwt_secret_key", "real-production-jwt-secret-key-not-placeholder"),
        ],
    )
    def test_rejects_populated_api_server_credentials(self, field: str, value: str) -> None:
        cfg = _make_valid_config()
        cfg["api_server"][field] = value
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize("pair", ["BTC/USDT:USDT", "ETH/USDT:USDT"])
    def test_rejects_futures_pair_notation_in_whitelist(self, pair: str) -> None:
        cfg = _make_valid_config()
        cfg["exchange"]["pair_whitelist"] = [pair]
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize(
        "bad_ip",
        ["0.0.0.0", "::", "192.168.1.10", "10.0.0.5", "8.8.8.8", "", "not-an-ip", None],
    )
    def test_rejects_non_loopback_api_server_when_enabled(self, bad_ip: Any) -> None:
        cfg = _make_valid_config()
        cfg["api_server"] = {
            "enabled": True,
            "listen_ip_address": bad_ip,
            "listen_port": 8080,
        }
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize(
        "bad_ip",
        ["0.0.0.0", "::", "192.168.1.10", "8.8.8.8", "", None],
    )
    def test_rejects_non_loopback_api_server_even_when_disabled(self, bad_ip: Any) -> None:
        cfg = _make_valid_config()
        cfg["api_server"] = {
            "enabled": False,
            "listen_ip_address": bad_ip,
            "listen_port": 8080,
        }
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config(cfg)

    @pytest.mark.parametrize("loopback_ip", ["127.0.0.1", "::1", "localhost"])
    def test_allows_loopback_api_server_when_enabled(self, loopback_ip: str) -> None:
        cfg = _make_valid_config()
        cfg["api_server"] = {
            "enabled": True,
            "listen_ip_address": loopback_ip,
            "listen_port": 8080,
        }
        validate_dryrun_config(cfg)

    def test_validate_file_rejects_invalid_json(self, tmp_path: Path) -> None:
        bad_file = tmp_path / "bad.json"
        bad_file.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(DryRunViolationError):
            validate_dryrun_config_file(bad_file)

    def test_validate_file_raises_on_missing_file(self, tmp_path: Path) -> None:
        missing = tmp_path / "does_not_exist.json"
        with pytest.raises(FileNotFoundError):
            validate_dryrun_config_file(missing)
