from __future__ import annotations

import unittest

from config.webui_config import (
    LocalWebUISecurityError,
    apply_local_webui_from_env,
    build_local_api_server_config,
    redact_api_server_config,
)
from env_loader import MissingEnvError


class TestLocalWebUIConfig(unittest.TestCase):
    def test_rejects_wildcard_and_public_ips(self) -> None:
        for bad_host in ("0.0.0.0", "::", "8.8.8.8", "192.168.1.10"):
            with self.assertRaises(LocalWebUISecurityError):
                build_local_api_server_config(host=bad_host, enabled=False)

        # Private LAN IP allowed only when explicitly opted in
        cfg = build_local_api_server_config(
            host="192.168.1.10",
            allow_private_lan=True,
            enabled=False,
        )
        self.assertEqual(cfg["listen_ip_address"], "192.168.1.10")

    def test_requires_env_credentials_and_strong_jwt_secret(self) -> None:
        with self.assertRaises(MissingEnvError):
            build_local_api_server_config(environ={"FREQTRADE_API_USERNAME": "admin"})

        with self.assertRaises(LocalWebUISecurityError):
            build_local_api_server_config(
                environ={
                    "FREQTRADE_API_USERNAME": "admin",
                    "FREQTRADE_API_PASSWORD": "dummy_password_value",
                    "FREQTRADE_API_JWT_SECRET": "dummy_short",
                }
            )

        env = {
            "FREQTRADE_API_USERNAME": "admin",
            "FREQTRADE_API_PASSWORD": "dummy_password_value",
            "FREQTRADE_API_JWT_SECRET": "dummy_jwt_secret_at_least_32_characters_long",
        }
        merged = apply_local_webui_from_env({"dry_run": True}, environ=env)
        api = merged["api_server"]
        self.assertTrue(api["enabled"])
        self.assertEqual(api["listen_ip_address"], "127.0.0.1")
        self.assertFalse(api["enable_openapi"])
        self.assertEqual(api["CORS_origins"], [])

        redacted = redact_api_server_config(merged)
        self.assertEqual(redacted["password"], "[REDACTED]")
        self.assertEqual(redacted["jwt_secret_key"], "[REDACTED]")
