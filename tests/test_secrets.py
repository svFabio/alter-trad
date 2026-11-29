"""Tests for secret hygiene, .env loading, and anti-leak repository scanning."""

from __future__ import annotations

import contextlib
import io
import logging
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_ENV_VARS = (
    "BYBIT_API_KEY",
    "BYBIT_API_SECRET",
    "TELEGRAM_TOKEN",
    "TELEGRAM_CHAT_ID",
    "FREQTRADE_API_USERNAME",
    "FREQTRADE_API_PASSWORD",
    "FREQTRADE_API_JWT_SECRET",
    "REDDIT_CLIENT_ID",
    "REDDIT_CLIENT_SECRET",
    "LLM_API_KEY",
)


def _synth_aws_key() -> str:
    return "AKIA" + "IOSFODNN7EXAMPLE"


def _synth_github_token() -> str:
    return "ghp_" + ("AbCdEf123456" * 3)


def _synth_telegram_token() -> str:
    return "123456789" + ":" + ("AbCdEfGhIjKlMnOpQrStUvWxYz012345678")


def _synth_api_key() -> str:
    return "sk-" + "proj-" + ("XyZ987654321" * 2)


def _synth_private_key_header() -> str:
    return "-----BEGIN " + "RSA PRIVATE " + "KEY-----"


def _synth_bybit_assignment() -> str:
    return "BYBIT_" + "API_KEY=" + "live_bybit_9876543210abcdef"


def _synth_secret_assignment() -> str:
    return "SEC" + "RET=" + "super_sensitive_credential_999"


class TestGitignoreAndEnvExample(unittest.TestCase):
    """Verify .env ignoring rules and .env.example template integrity."""

    def test_env_files_are_gitignored(self) -> None:
        for candidate in (".env", ".env.local", ".env.production"):
            proc = subprocess.run(
                ["git", "check-ignore", "-q", candidate],
                cwd=REPO_ROOT,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{candidate} must be ignored by git")

    def test_env_example_exists_and_is_not_ignored(self) -> None:
        env_example = REPO_ROOT / ".env.example"
        self.assertTrue(env_example.is_file(), ".env.example must exist at repo root")

        proc = subprocess.run(
            ["git", "check-ignore", "-q", ".env.example"],
            cwd=REPO_ROOT,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0, ".env.example must not be ignored by git")

    def test_env_example_documents_required_vars_without_real_secrets(self) -> None:
        content = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        defined: dict[str, str] = {}
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            defined[key.strip()] = value.strip().strip("\"'")

        for var in REQUIRED_ENV_VARS:
            self.assertIn(var, defined, f"{var} must be documented in .env.example")
            val = defined[var]
            is_safe_empty_or_placeholder = (
                val == ""
                or val.startswith("<")
                or val.lower().startswith("your_")
                or "placeholder" in val.lower()
                or "changeme" in val.lower()
            )
            self.assertTrue(
                is_safe_empty_or_placeholder,
                f"{var} in .env.example must not contain a real secret",
            )


class TestEnvLoader(unittest.TestCase):
    """Verify stdlib env_loader behavior, precedence, and secret redaction."""

    def test_load_env_parses_syntax_without_overwriting_existing(self) -> None:
        import env_loader

        key_a = "SAMPLE_" + "ENV_A"
        key_b = "SAMPLE_" + "ENV_B"
        key_c = "SAMPLE_" + "ENV_C"
        fake_secret = "token_" + "abc123xyz"
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(
                "\n".join(
                    [
                        "# Comment line",
                        "",
                        f"{key_a}={fake_secret} # inline comment",
                        f"export {key_b}='single_quoted_value'",
                        f'{key_c}="double_quoted_value"',
                        "EMPTY_VAR=",
                    ]
                ),
                encoding="utf-8",
            )
            target_env = {key_a: "already_set_in_process"}
            loaded = env_loader.load_env(env_file, environ=target_env)

        self.assertEqual(target_env[key_a], "already_set_in_process")
        self.assertEqual(target_env[key_b], "single_quoted_value")
        self.assertEqual(target_env[key_c], "double_quoted_value")
        self.assertEqual(target_env["EMPTY_VAR"], "")
        self.assertNotIn(key_a, loaded)

    def test_load_env_override_overwrites_existing(self) -> None:
        import env_loader

        key_a = "SAMPLE_" + "ENV_A"
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(f"{key_a}=from_file\n", encoding="utf-8")
            target_env = {key_a: "existing_val"}
            loaded = env_loader.load_env(env_file, override=True, environ=target_env)

        self.assertEqual(target_env[key_a], "from_file")
        self.assertEqual(loaded, {key_a: "from_file"})

    def test_load_env_missing_file_returns_empty_dict(self) -> None:
        import env_loader

        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "nonexistent.env"
            target_env: dict[str, str] = {}
            loaded = env_loader.load_env(missing, environ=target_env)

        self.assertEqual(loaded, {})
        self.assertEqual(target_env, {})

    def test_require_env_and_redaction_never_leak_secrets(self) -> None:
        import env_loader

        key_a = "BYBIT_" + "API_KEY"
        key_b = "BYBIT_" + "API_SECRET"
        key_missing = "TELEGRAM_" + "TOKEN"
        secret_a = "very_secret_" + "value_12345"
        secret_b = "jwt_secret_" + "value_67890"
        target_env = {
            key_a: secret_a,
            key_b: secret_b,
            "EMPTY_TOKEN": "   ",
        }

        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        log_buf = io.StringIO()
        handler = logging.StreamHandler(log_buf)
        root_logger = logging.getLogger()
        old_level = root_logger.level
        root_logger.setLevel(logging.DEBUG)
        root_logger.addHandler(handler)
        try:
            with (
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                resolved = env_loader.require_env([key_a, key_b], environ=target_env)
                self.assertEqual(resolved[key_a], secret_a)
                self.assertEqual(resolved[key_b], secret_b)

                with self.assertRaises(env_loader.MissingEnvError) as ctx:
                    env_loader.require_env(
                        [key_a, "EMPTY_TOKEN", key_missing],
                        environ=target_env,
                    )

                redacted_val = env_loader.redact_value(secret_a)
                redacted_map = env_loader.redact_mapping({key_a: secret_a, "MODE": "dry_run"})
                summary = env_loader.safe_env_summary(
                    [key_a, key_missing],
                    environ=target_env,
                )
        finally:
            root_logger.removeHandler(handler)
            root_logger.setLevel(old_level)

        err_msg = str(ctx.exception)
        self.assertIn("EMPTY_TOKEN", err_msg)
        self.assertIn(key_missing, err_msg)
        self.assertNotIn(secret_a, err_msg)
        self.assertNotIn(secret_b, err_msg)

        self.assertNotIn(secret_a, redacted_val)
        self.assertNotIn(secret_a, redacted_map[key_a])
        self.assertEqual(redacted_map["MODE"], "dry_run")
        self.assertNotIn(secret_a, summary[key_a])
        self.assertEqual(summary[key_missing], "<unset>")

        captured = stdout_buf.getvalue() + stderr_buf.getvalue() + log_buf.getvalue()
        self.assertNotIn(secret_a, captured)
        self.assertNotIn(secret_b, captured)

    def test_comment_only_values_parse_empty_and_fail_require_env(self) -> None:
        import env_loader

        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(
                "SAMPLE_A= # inline comment\nSAMPLE_B=# comment\n",
                encoding="utf-8",
            )
            target_env: dict[str, str] = {}
            loaded = env_loader.load_env(env_file, environ=target_env)

        self.assertEqual(loaded, {"SAMPLE_A": "", "SAMPLE_B": ""})
        with self.assertRaises(env_loader.MissingEnvError) as ctx:
            env_loader.require_env(["SAMPLE_A", "SAMPLE_B"], environ=target_env)
        self.assertIn("SAMPLE_A", str(ctx.exception))
        self.assertIn("SAMPLE_B", str(ctx.exception))

    def test_double_quoted_escapes(self) -> None:
        import env_loader

        item = env_loader.parse_env_line(r'SAMPLE_ESC="line1\nline2\\path\"quoted\""')
        self.assertEqual(item, ("SAMPLE_ESC", 'line1\nline2\\path"quoted"'))


class TestCheckSecrets(unittest.TestCase):
    """Verify scripts/check_secrets.py detects leaked credentials and passes clean repo."""

    @staticmethod
    def _import_scanner():
        scripts_dir = str(REPO_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import check_secrets

        return check_secrets

    def test_scan_paths_flags_all_secret_patterns(self) -> None:
        check_secrets = self._import_scanner()
        samples = {
            "aws.txt": f"AWS_ACCESS_KEY_ID={_synth_aws_key()}\n",
            "github.txt": f"token = '{_synth_github_token()}'\n",
            "telegram.txt": "TELEGRAM_" + "TOKEN" + f"={_synth_telegram_token()}\n",
            "api.txt": f"OPENAI={_synth_api_key()}\n",
            "key.pem": f"{_synth_private_key_header()}\nMIIEowIBAAKCAQEA...\n",
            "bybit.env": f"{_synth_bybit_assignment()}\n",
            "secret.env": f"{_synth_secret_assignment()}\n",
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for name, body in samples.items():
                target = root / name
                target.write_text(body, encoding="utf-8")
                findings = check_secrets.scan_paths([target])
                self.assertTrue(findings, f"Expected finding for {name}")
                exit_code = check_secrets.main([str(target)])
                self.assertNotEqual(exit_code, 0, f"Expected non-zero exit for {name}")

    def test_scan_paths_allows_placeholders(self) -> None:
        check_secrets = self._import_scanner()
        with tempfile.TemporaryDirectory() as tmpdir:
            template = Path(tmpdir) / ".env.example"
            lines = [
                "BYBIT_" + "API_KEY=",
                "BYBIT_" + "API_SECRET=<your_bybit_secret>",
                "TELEGRAM_" + "TOKEN=your_telegram_token",
                "LLM_" + "API_KEY=changeme",
            ]
            template.write_text("\n".join(lines) + "\n", encoding="utf-8")
            findings = check_secrets.scan_paths([template])
            self.assertEqual(findings, [])
            self.assertEqual(check_secrets.main([str(template)]), 0)

    def test_scan_diff_flags_added_secrets_and_ignores_removed_lines(self) -> None:
        check_secrets = self._import_scanner()
        diff_text = "\n".join(
            [
                "diff --git a/config.py b/config.py",
                "index 1111111..2222222 100644",
                "--- a/config.py",
                "+++ b/config.py",
                "@@ -1,2 +1,2 @@",
                f"-{_synth_bybit_assignment()}",
                "+BYBIT_API_KEY=",
                f"+{_synth_github_token()}",
            ]
        )
        findings = check_secrets.scan_diff(diff_text)
        self.assertEqual(len(findings), 1)
        self.assertIn("config.py", str(findings[0].path))

    def test_staged_diff_check_fails_when_secret_staged(self) -> None:
        check_secrets = self._import_scanner()
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=repo,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Test User"],
                cwd=repo,
                check=True,
            )
            clean_file = repo / "app.py"
            clean_file.write_text("VALUE = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

            clean_file.write_text(f"{_synth_bybit_assignment()}\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=repo, check=True)

            exit_code = check_secrets.main(["--staged", "--repo-root", str(repo)])
            self.assertNotEqual(exit_code, 0)

    def test_clean_repository_passes_scanner(self) -> None:
        check_secrets = self._import_scanner()
        exit_code = check_secrets.main(["--repo-root", str(REPO_ROOT)])
        self.assertEqual(exit_code, 0)
        new_files = [
            REPO_ROOT / ".env.example",
            REPO_ROOT / "env_loader.py",
            REPO_ROOT / "scripts" / "check_secrets.py",
            REPO_ROOT / "tests" / "test_secrets.py",
        ]
        self.assertEqual(check_secrets.scan_paths(new_files), [])

    def test_scan_diff_handles_plus_plus_lines_and_no_newline_marker(self) -> None:
        check_secrets = self._import_scanner()
        diff_text = "\n".join(
            [
                "diff --git a/notes.txt b/notes.txt",
                "index 1111111..2222222 100644",
                "--- a/notes.txt",
                "+++ b/notes.txt",
                "@@ -1,2 +1,2 @@",
                " header",
                r"\ No newline at end of file",
                f"+++{_synth_bybit_assignment()}",
            ]
        )
        findings = check_secrets.scan_diff(diff_text)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].path, "notes.txt")
        self.assertEqual(findings[0].line_number, 2)

    def test_unquoted_password_with_hash_caught_and_comment_ignored(self) -> None:
        check_secrets = self._import_scanner()
        pwd_val = "a1b#" + "realpassword"
        dirty = "FREQTRADE_API_" + "PASSWORD=" + pwd_val
        comment_spaced = "FREQTRADE_API_" + "PASSWORD= # just a comment"
        comment_tight = "FREQTRADE_API_" + "PASSWORD=#comment"

        dirty_findings = check_secrets.scan_text(dirty, source="dirty.env")
        self.assertEqual(len(dirty_findings), 1)
        self.assertEqual(dirty_findings[0].rule, "credential_assignment")
        self.assertEqual(check_secrets.scan_text(comment_spaced, source="ok1.env"), [])
        self.assertEqual(check_secrets.scan_text(comment_tight, source="ok2.env"), [])

    def test_cli_output_never_prints_matched_secret_value(self) -> None:
        check_secrets = self._import_scanner()
        aws = _synth_aws_key()
        pwd = "a1b#" + "realpassword"
        bybit_val = "live_bybit_" + "secret_98765"
        with tempfile.TemporaryDirectory() as tmpdir:
            dirty = Path(tmpdir) / "leaks.env"
            dirty.write_text(
                f"AWS_KEY={aws}\n"
                + ("FREQTRADE_API_" + "PASSWORD" + "=" + pwd + "\n")
                + ("BYBIT_" + "API_KEY" + "=" + bybit_val + "\n"),
                encoding="utf-8",
            )
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with (
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                exit_code = check_secrets.main([str(dirty)])

        output = stdout_buf.getvalue() + stderr_buf.getvalue()
        self.assertNotEqual(exit_code, 0)
        self.assertNotIn(aws, output)
        self.assertNotIn(pwd, output)
        self.assertNotIn(bybit_val, output)

    def test_diff_mode_allowlist_and_binary_skip(self) -> None:
        check_secrets = self._import_scanner()
        allowlisted = f"{_synth_aws_key()}  # pragma: allowlist secret\n"
        self.assertEqual(check_secrets.scan_text(allowlisted, source="allowed.txt"), [])

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir)
            bin_file = repo / "blob.bin"
            bin_file.write_bytes(b"\x00\x01\x02" + _synth_aws_key().encode("ascii"))
            self.assertEqual(check_secrets.scan_paths([bin_file]), [])

            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=repo,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Test User"],
                cwd=repo,
                check=True,
            )
            tracked = repo / "settings.py"
            tracked.write_text("VALUE = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "settings.py"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

            tracked.write_text(f"{_synth_bybit_assignment()}\n", encoding="utf-8")
            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with (
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                exit_code = check_secrets.main(["--diff", "--repo-root", str(repo)])
            self.assertNotEqual(exit_code, 0)
            self.assertNotIn("live_bybit_9876543210abcdef", stdout_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
