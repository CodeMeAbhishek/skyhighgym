"""Rewrite user-visible strftime patterns in Python to DD-MM-YYYY.

Skips ISO Y-m-d used for HTML date inputs, APIs, filenames, and Excel machine cols
when clearly not display copy (heuristic: leave %Y-%m-%d alone).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Order matters (longer first).
REPLACEMENTS = [
    ("%d %b, %Y %I:%M %p", "%d-%m-%Y %I:%M %p"),
    ("%d %b %Y %I:%M %p", "%d-%m-%Y %I:%M %p"),
    ("%d %b %Y %H:%M", "%d-%m-%Y %H:%M"),
    ("%d %b, %Y", "%d-%m-%Y"),
    ("%d %b %Y", "%d-%m-%Y"),
    ("%d/%m/%Y", "%d-%m-%Y"),
    ("%d/%m/%y", "%d-%m-%Y"),
    ("%d-%m-%y", "%d-%m-%Y"),
]

SKIP_DIRS = {".venv", "node_modules", "artifacts", "migrations", "scripts", ".git"}


def main() -> None:
    files = 0
    reps = 0
    for path in ROOT.rglob("*.py"):
        if any(x in path.parts for x in SKIP_DIRS):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        new = text
        for old, new_fmt in REPLACEMENTS:
            if old in new:
                count = new.count(old)
                new = new.replace(old, new_fmt)
                reps += count
        if new != text:
            path.write_text(new, encoding="utf-8")
            files += 1
            print(f"updated {path.relative_to(ROOT)}")
    print(f"files={files} replacements={reps}")


if __name__ == "__main__":
    main()
