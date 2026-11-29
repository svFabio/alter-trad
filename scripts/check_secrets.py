#!/usr/bin/env python3
"""Preventive secret scanner for git-tracked files, arbitrary paths, and git diffs."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Finding:
    """Represents a potential secret detected by the scanner."""

    path: str
    line_number: int
    rule: str
    detail: str


_ALLOWLIST_MARKER = "pragma: allowlist secret"

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key",
        re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    ),
    (
        "aws_access_key",
        re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ),
    (
        "github_token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,})\b"),
    ),
    (
        "telegram_bot_token",
        re.compile(r"\b[0-9]{8,10}:[A-Za-z0-9_-]{35}\b"),
    ),
    (
        "api_key_token",
        re.compile(
            r"\b(?:"
            r"sk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}"
            r"|sk_live_[A-Za-z0-9]{16,}"
            r"|AIza[0-9A-Za-z_-]{35}"
            r"|xox[baprs]-[0-9A-Za-z-]{10,}"
            r")\b"
        ),
    ),
)

_ASSIGNMENT_RE = re.compile(
    r"""(?:^|[\s,{])(?:export\s+)?["']?"""
    r"""(?P<key>(?:[A-Z][A-Z0-9_]*(?:API_KEY|API_SECRET|JWT_SECRET|CLIENT_SECRET|PRIVATE_KEY)"""
    r"""|BYBIT_API_KEY|BYBIT_API_SECRET|TELEGRAM_TOKEN|FREQTRADE_API_PASSWORD"""
    r"""|FREQTRADE_API_JWT_SECRET|REDDIT_CLIENT_SECRET|LLM_API_KEY|SECRET|API_KEY))"""
    r"""["']?\s*(?:=|:)\s*(?P<val>"[^"\n]*"|'[^'\n]*'|[^\s#;,}"']+)"""
)

_PLACEHOLDER_EXACT = frozenset(
    {
        "",
        "changeme",
        "example",
        "false",
        "none",
        "null",
        "placeholder",
        "redact",
        "redacted",
        "replace_me",
        "true",
    }
)
_PLACEHOLDER_PREFIXES = ("your_", "example_", "placeholder_", "dummy_", "fake_")
_REPEATED_MASK_RE = re.compile(r"^[xX*.\-]+$")
_DIFF_HEADER_RE = re.compile(r"^\+\+\+\s+(?:[abiwco]/)?(.+)$")
_DIFF_HUNK_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@")


def _is_placeholder(raw_value: str) -> bool:
    """Return True when an assigned credential value is empty or a safe placeholder."""
    cleaned = raw_value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
        cleaned = cleaned[1:-1].strip()

    lowered = cleaned.lower()
    if lowered in _PLACEHOLDER_EXACT:
        return True
    if lowered.startswith(_PLACEHOLDER_PREFIXES):
        return True
    if _REPEATED_MASK_RE.match(cleaned):
        return True
    if (cleaned.startswith("<") and cleaned.endswith(">")) or (
        cleaned.startswith("{{") and cleaned.endswith("}}")
    ):
        return True
    if cleaned.startswith(("${", "$(", "$")):
        return True
    if cleaned.startswith(("os.getenv", "os.environ", "env_loader.")):
        return True
    return len(cleaned) < 4


def _scan_line(line: str, source: str, line_number: int) -> list[Finding]:
    """Check a single text line against secret patterns and credential assignments."""
    if _ALLOWLIST_MARKER in line:
        return []

    findings: list[Finding] = []
    for rule_name, pattern in _SECRET_PATTERNS:
        if pattern.search(line):
            # Ignore documentation examples containing explicit `<...>` placeholder markers.
            if rule_name == "private_key" and "<...>" in line:
                continue
            findings.append(
                Finding(
                    path=source,
                    line_number=line_number,
                    rule=rule_name,
                    detail=f"Matched {rule_name} pattern",
                )
            )

    for match in _ASSIGNMENT_RE.finditer(line):
        key = match.group("key")
        val = match.group("val")
        if not _is_placeholder(val):
            findings.append(
                Finding(
                    path=source,
                    line_number=line_number,
                    rule="credential_assignment",
                    detail=f"Non-placeholder value assigned to {key}",
                )
            )
    return findings


def scan_text(text: str, *, source: str = "<input>") -> list[Finding]:
    """Scan a multi-line string and return any secret findings."""
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        findings.extend(_scan_line(line, source, line_number))
    return findings


def _is_binary_file(path: Path) -> bool:
    """Heuristically detect binary files by checking for NUL bytes in the header."""
    try:
        with path.open("rb") as handle:
            chunk = handle.read(8192)
    except OSError:
        return True
    return b"\x00" in chunk


def _iter_files(paths: Iterable[str | Path]) -> Iterable[Path]:
    """Yield regular files from a mixture of file and directory paths."""
    for raw in paths:
        target = Path(raw)
        if target.is_file():
            yield target
        elif target.is_dir():
            for child in sorted(target.rglob("*")):
                if child.is_file() and ".git" not in child.parts:
                    yield child


def scan_paths(paths: Iterable[str | Path]) -> list[Finding]:
    """Scan files or directories on disk for potential secrets."""
    findings: list[Finding] = []
    for file_path in _iter_files(paths):
        if _is_binary_file(file_path):
            continue
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        findings.extend(scan_text(content, source=str(file_path)))
    return findings


def scan_diff(diff_text: str) -> list[Finding]:
    """Scan added lines (`+`) in a unified git diff for potential secrets."""
    findings: list[Finding] = []
    current_file = "<diff>"
    current_line = 0

    for raw_line in diff_text.splitlines():
        header_match = _DIFF_HEADER_RE.match(raw_line)
        if header_match:
            current_file = header_match.group(1)
            continue

        hunk_match = _DIFF_HUNK_RE.match(raw_line)
        if hunk_match:
            current_line = int(hunk_match.group(1))
            continue

        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            findings.extend(_scan_line(raw_line[1:], current_file, current_line))
            current_line += 1
        elif not raw_line.startswith("-"):
            current_line += 1

    return findings


def _git_tracked_files(repo_root: Path) -> list[Path]:
    """Return all git-tracked files under `repo_root`."""
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        capture_output=True,
        check=True,
    )
    entries = [
        item.decode("utf-8", errors="replace") for item in proc.stdout.split(b"\x00") if item
    ]
    return [repo_root / entry for entry in entries if (repo_root / entry).is_file()]


def _git_diff_text(repo_root: Path, *, staged_only: bool) -> str:
    """Return unified diff text for staged changes or all working-tree changes."""
    if staged_only:
        proc = subprocess.run(
            ["git", "diff", "--cached", "--unified=0", "--no-color"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        return proc.stdout

    parts: list[str] = []
    for extra_args in ([], ["--cached"]):
        proc = subprocess.run(
            ["git", "diff", *extra_args, "--unified=0", "--no-color"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        if proc.stdout:
            parts.append(proc.stdout)
    return "\n".join(parts)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse CLI arguments for the secret scanner."""
    parser = argparse.ArgumentParser(
        description="Scan tracked files, paths, or git diffs for leaked secrets."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional files or directories to scan instead of git-tracked files.",
    )
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Scan only staged git diff additions.",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="Scan both unstaged and staged git diff additions.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root directory (defaults to project root).",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the secret scanner CLI and return 0 if clean or 1 if findings exist."""
    args = _parse_args(argv)
    repo_root = args.repo_root.resolve()

    if args.staged or args.diff:
        diff_text = _git_diff_text(repo_root, staged_only=args.staged)
        findings = scan_diff(diff_text)
    elif args.paths:
        findings = scan_paths(args.paths)
    else:
        findings = scan_paths(_git_tracked_files(repo_root))

    if findings:
        for item in findings:
            print(f"[SECRET-SCAN] {item.path}:{item.line_number}: {item.rule} - {item.detail}")
        print(f"Found {len(findings)} potential secret leak(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
