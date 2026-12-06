"""Fail a public release on common credentials and personal information.

This supplements, not replaces, review by a human and GitHub's secret scanner.
Only explicitly non-real example.com test identities are allowlisted.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = {
    "GitHub token": re.compile(r"\b(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{20,}\b"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Private key": re.compile(r"-----BEGIN (?:OPENSSH|RSA|EC|DSA)? ?PRIVATE KEY"),
    "JWT": re.compile(
        r"\beyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\b"
    ),
    "Private IPv4": re.compile(r"\b(?:192\.168|10)\.\d{1,3}\.\d{1,3}\b"),
    "Secret assignment": re.compile(
        r"(?i)\b(?:api_key|access_token|secret_key|private_key)\s*[:=]\s*['\"][A-Za-z0-9/_+=.-]{20,}['\"]"
    ),
}
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PUBLIC_TEXT_SUFFIXES = {
    ".py",
    ".json",
    ".md",
    ".toml",
    ".yml",
    ".yaml",
    ".html",
    ".xml",
    ".txt",
}


def main() -> int:
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    )
    files = [Path(name.decode()) for name in result.stdout.split(b"\0") if name]
    problems = []
    for path in files:
        if path.suffix not in PUBLIC_TEXT_SUFFIXES:
            continue
        try:
            content = (ROOT / path).read_text()
        except UnicodeDecodeError:
            problems.append(f"{path}: unexpectedly non-text")
            continue
        for line_num, line in enumerate(content.splitlines(), start=1):
            for kind, pattern in PATTERNS.items():
                if pattern.search(line):
                    problems.append(f"{path}:{line_num}: {kind}")
            for match in EMAIL_RE.finditer(line):
                domain = match.group().rsplit("@", 1)[1].lower()
                if domain not in {"example.com", "users.noreply.github.com"}:
                    problems.append(f"{path}:{line_num}: email address")
    print(f"Audited {len(files)} tracked release files")
    for problem in problems:
        print("BLOCK:", problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
