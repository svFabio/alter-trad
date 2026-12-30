from __future__ import annotations

import unittest

from config.telegram_config import (
    apply_telegram_from_env,
    build_telegram_config,
    redact_telegram_config,
)
from env_loader import MissingEnvError


class TestTelegramConfig(unittest.TestCase):
    def test_requires_env_vars_without_leaking_values(self) -> None:
        with self.assertRaises(MissingEnvError) as ctx:
            build_telegram_config(environ={"TELEGRAM_TOKEN": "dummy_telegram_token"})
        self.assertIn("TELEGRAM_CHAT_ID", str(ctx.exception))
        self.assertNotIn("dummy_telegram_token", str(ctx.exception))

    def test_builds_dryrun_alert_config_and_redacts_token(self) -> None:
        env = {
            "TELEGRAM_TOKEN": "dummy_telegram_token",
            "TELEGRAM_CHAT_ID": "123456789",
        }
        merged = apply_telegram_from_env({"dry_run": True, "telegram": {}}, environ=env)
        tg = merged["telegram"]
        self.assertTrue(tg["enabled"])
        self.assertEqual(tg["notification_settings"]["entry"], "on")
        self.assertEqual(tg["notification_settings"]["exit_fill"], "on")

        redacted = redact_telegram_config(merged)
        self.assertEqual(redacted["token"], "[REDACTED]")
        self.assertEqual(redacted["chat_id"], "123456789")
