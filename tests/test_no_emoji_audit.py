"""Audit test ensuring zero Unicode emoji characters exist in source files."""

from __future__ import annotations

import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SCAN_DIRS = ["apps", "config", "templates", "static"]
SCAN_EXTS = {".py", ".html", ".css", ".js"}

# Covers standard emoji blocks while excluding Thai script (U+0E00-U+0E7F)
# and common punctuation / typography.
EMOJI_RE = re.compile(
    "["
    "\U0001f300-\U0001faff"
    "\U00002600-\U000026ff"
    "\U00002700-\U000027bf"
    "\U0001f1e6-\U0001f1ff"
    "\U0001f000-\U0001f02f"
    "]",
    flags=re.UNICODE,
)


def test_no_unicode_emojis_in_source_files():
    offenders: list[str] = []
    for folder in SCAN_DIRS:
        root = BASE_DIR / folder
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SCAN_EXTS:
                continue
            text = path.read_text(encoding="utf-8")
            for lineno, line in enumerate(text.splitlines(), start=1):
                match = EMOJI_RE.search(line)
                if match:
                    rel = path.relative_to(BASE_DIR)
                    offenders.append(f"{rel}:{lineno} -> U+{ord(match.group()):04X}")

    assert not offenders, "Found Unicode emoji characters:\n" + "\n".join(offenders)
