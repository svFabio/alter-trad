"""Stdlib-only `.env` loader, validator, and safe secret redaction helpers."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping, MutableMapping
from pathlib import Path


_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_INLINE_COMMENT_RE = re.compile(r"\s+#.*$")
_SENSITIVE_KEY_TOKENS = (
    "KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASS",
    "AUTH",
    "JWT",
    "CREDENTIAL",
    "PRIVATE",
)
_REDACTED = "[REDACTED]"


class MissingEnvError(ValueError):
    """Raised when one or more required environment variables are missing or empty."""


def _parse_double_quoted(raw: str) -> str:
    """Decode a double-quoted `.env` value up to the closing unescaped quote."""
    out: list[str] = []
    escapes = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
    idx = 1
    while idx < len(raw):
        ch = raw[idx]
        if ch == "\\" and idx + 1 < len(raw):
            nxt = raw[idx + 1]
            out.append(escapes.get(nxt, "\\" + nxt))
            idx += 2
            continue
        if ch == '"':
            return "".join(out)
        out.append(ch)
        idx += 1
    return "".join(out)


def _parse_single_quoted(raw: str) -> str:
    """Extract a single-quoted `.env` value up to the closing single quote."""
    end = raw.find("'", 1)
    if end == -1:
        return raw[1:]
    return raw[1:end]


def _parse_value(raw_value: str) -> str:
    """Parse quoted or unquoted `.env` value text."""
    stripped = raw_value.strip()
    if not stripped or stripped.startswith("#"):
        return ""
    if stripped.startswith('"'):
        return _parse_double_quoted(stripped)
    if stripped.startswith("'"):
        return _parse_single_quoted(stripped)
    return _INLINE_COMMENT_RE.sub("", stripped).strip()


def parse_env_line(line: str) -> tuple[str, str] | None:
    """Parse a single `.env` line into `(key, value)`, or `None` for blanks/comments."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[len("export ") :].lstrip()
    if "=" not in stripped:
        return None
    key, raw_value = stripped.split("=", 1)
    clean_key = key.strip()
    if not _ENV_KEY_RE.match(clean_key):
        return None
    return clean_key, _parse_value(raw_value)


def parse_env_file(path: str | Path) -> dict[str, str]:
    """Read and parse all key/value pairs from a `.env` file."""
    env_path = Path(path)
    if not env_path.is_file():
        return {}
    parsed: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        item = parse_env_line(line)
        if item is not None:
            key, value = item
            parsed[key] = value
    return parsed


def load_env(
    path: str | Path = ".env",
    *,
    override: bool = False,
    environ: MutableMapping[str, str] | None = None,
) -> dict[str, str]:
    """Load variables from `path` into `environ` (defaults to `os.environ`).

    Existing keys in `environ` are preserved unless `override=True`.
    Returns a dictionary of keys that were written to `environ`.
    """
    target: MutableMapping[str, str] = os.environ if environ is None else environ
    parsed = parse_env_file(path)
    applied: dict[str, str] = {}
    for key, value in parsed.items():
        if override or key not in target:
            target[key] = value
            applied[key] = value
    return applied


def require_env(
    keys: Iterable[str],
    *,
    environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Validate that every key in `keys` is present and non-empty in `environ`.

    Error messages intentionally include only variable names and never secret values.
    """
    source: Mapping[str, str] = os.environ if environ is None else environ
    resolved: dict[str, str] = {}
    missing: list[str] = []
    for key in keys:
        val = source.get(key)
        if val is None or not val.strip():
            missing.append(key)
        else:
            resolved[key] = val
    if missing:
        joined = ", ".join(missing)
        raise MissingEnvError(f"Missing required environment variable(s): {joined}")
    return resolved


def redact_value(value: str | None) -> str:
    """Return a safe redacted representation without exposing secret characters."""
    if value is None or not value.strip():
        return "<unset>"
    return _REDACTED


def _is_sensitive_key(key: str, extra_keys: set[str]) -> bool:
    """Determine whether an environment variable name is likely sensitive."""
    upper = key.upper()
    if upper in extra_keys:
        return True
    return any(token in upper for token in _SENSITIVE_KEY_TOKENS)


def redact_mapping(
    mapping: Mapping[str, str],
    *,
    sensitive_keys: Iterable[str] | None = None,
) -> dict[str, str]:
    """Return a copy of `mapping` with sensitive values replaced by `[REDACTED]`."""
    extra = {k.upper() for k in (sensitive_keys or ())}
    return {
        key: (redact_value(val) if _is_sensitive_key(key, extra) else val)
        for key, val in mapping.items()
    }


def safe_env_summary(
    keys: Iterable[str],
    *,
    environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Summarize whether each requested variable is set without revealing values."""
    source: Mapping[str, str] = os.environ if environ is None else environ
    return {key: redact_value(source.get(key)) for key in keys}
