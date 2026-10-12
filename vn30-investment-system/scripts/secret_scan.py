"""Fallback secret scan of staged changes, used when gitleaks is not installed.

Exit code 1 (blocks the commit) when an added line looks like a credential.
Usage: python scripts/secret_scan.py            # scan `git diff --cached`
       python scripts/secret_scan.py FILE ...   # scan files
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "vnstock-api-key": re.compile(r"vnstock_[0-9a-f]{32}"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "github-token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    "hf-token": re.compile(r"hf_[A-Za-z0-9]{30,}"),
    "generic-assignment": re.compile(
        r"(?i)\b(api[_-]?key|secret|token|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{20,}"
    ),
}
# A committed .env is a leak even when no pattern matches.
FORBIDDEN_FILES = re.compile(r"(^|/)\.env(\.(?!example$)[^/]*)?$")


def scan_text(text: str, origin: str) -> list[str]:
    return [
        f"{origin}: {name}"
        for line in text.splitlines()
        for name, pattern in PATTERNS.items()
        if pattern.search(line)
    ]


def staged() -> list[str]:
    names = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    findings = [f"{name}: forbidden .env file" for name in names if FORBIDDEN_FILES.search(name)]
    diff = subprocess.run(
        ["git", "diff", "--cached", "-U0", "--no-color"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout
    current = "?"
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            findings += scan_text(line[1:], current)
    return findings


def main(argv: list[str]) -> int:
    if argv:
        findings = [
            hit
            for name in argv
            for hit in scan_text(Path(name).read_text(encoding="utf-8", errors="replace"), name)
        ]
    else:
        findings = staged()
    for finding in findings:
        # Never echo the matched value itself.
        print(f"SECRET? {finding}", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
