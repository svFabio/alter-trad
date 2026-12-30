"""Local-only FreqUI / REST API configuration builder reading credentials from env."""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from env_loader import redact_value, require_env


class LocalWebUISecurityError(ValueError):
    """Raised when FreqUI configuration exposes a non-local address or weak JWT secret."""


def validate_local_bind_host(host: str, *, allow_private_lan: bool = False) -> str:
    """Validate that `host` is strictly loopback (or private LAN when explicitly allowed)."""
    cleaned = host.strip()
    if not cleaned:
        raise LocalWebUISecurityError("api_server listen_ip_address must not be empty.")
    if cleaned.lower() == "localhost":
        return "127.0.0.1"

    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise LocalWebUISecurityError(
            f"Invalid api_server listen_ip_address: {host!r}"
        ) from exc

    if ip.is_unspecified:
        raise LocalWebUISecurityError(
            f"Refusing wildcard bind {host!r}; FreqUI must not bind to 0.0.0.0 or ::."
        )
    if ip.is_loopback:
        return str(ip)
    if allow_private_lan and ip.is_private:
        return str(ip)

    raise LocalWebUISecurityError(
        f"Refusing public/non-local FreqUI bind address: {host!r}."
    )


def build_local_api_server_config(
    *,
    environ: Mapping[str, str] | None = None,
    host: str = "127.0.0.1",
    port: int = 8080,
    allow_private_lan: bool = False,
    enabled: bool = True,
) -> dict[str, Any]:
    """Build a local-only FreqUI `api_server` dict with credentials from environment."""
    safe_host = validate_local_bind_host(host, allow_private_lan=allow_private_lan)
    if not 1024 <= port <= 65535:
        raise LocalWebUISecurityError(
            f"api_server listen_port must be in [1024, 65535], got {port}."
        )

    if not enabled:
        return {
            "enabled": False,
            "listen_ip_address": safe_host,
            "listen_port": port,
            "verbosity": "error",
            "enable_openapi": False,
            "jwt_secret_key": "",
            "ws_token": "",
            "CORS_origins": [],
            "username": "",
            "password": "",
        }

    creds = require_env(
        ["FREQTRADE_API_USERNAME", "FREQTRADE_API_PASSWORD", "FREQTRADE_API_JWT_SECRET"],
        environ=environ,
    )
    jwt_secret = creds["FREQTRADE_API_JWT_SECRET"].strip()
    if len(jwt_secret) < 32:
        raise LocalWebUISecurityError(
            "FREQTRADE_API_JWT_SECRET must be at least 32 characters long."
        )

    return {
        "enabled": True,
        "listen_ip_address": safe_host,
        "listen_port": port,
        "verbosity": "error",
        "enable_openapi": False,
        "jwt_secret_key": jwt_secret,
        "ws_token": "",
        "CORS_origins": [],
        "username": creds["FREQTRADE_API_USERNAME"],
        "password": creds["FREQTRADE_API_PASSWORD"],
    }


def apply_local_webui_from_env(
    base_config: Mapping[str, Any],
    *,
    environ: Mapping[str, str] | None = None,
    host: str = "127.0.0.1",
    port: int = 8080,
    allow_private_lan: bool = False,
    enabled: bool = True,
) -> dict[str, Any]:
    """Return a copy of `base_config` with local-only `api_server` injected from env."""
    updated = deepcopy(dict(base_config))
    updated["api_server"] = build_local_api_server_config(
        environ=environ,
        host=host,
        port=port,
        allow_private_lan=allow_private_lan,
        enabled=enabled,
    )
    return updated


def redact_api_server_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return a safe copy of `api_server` config with sensitive fields redacted."""
    api_cfg = dict(config.get("api_server", config))
    for secret_key in ("password", "jwt_secret_key", "ws_token"):
        if secret_key in api_cfg:
            api_cfg[secret_key] = redact_value(str(api_cfg[secret_key]))
    return api_cfg
