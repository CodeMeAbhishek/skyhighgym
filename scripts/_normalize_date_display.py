"""Rewrite human-visible |date: formats in templates to DD-MM-YYYY (d-m-Y).

Keeps Y-m-d (HTML date inputs / query values), time-only formats, and month labels.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Longer keys first so partial replaces don't break compound formats.
REPLACEMENTS = [
    ("d M, Y g:i A", "d-m-Y g:i A"),
    ("d M Y, H:i", "d-m-Y H:i"),
    ("d M, Y H:i", "d-m-Y H:i"),
    ("d M Y H:i", "d-m-Y H:i"),
    ("M d, Y H:i", "d-m-Y H:i"),
    ("l, d M Y", "d-m-Y"),
    ("D, M d, Y", "d-m-Y"),
    ("D, d M Y", "d-m-Y"),
    ("d M, H:i", "d-m-Y H:i"),
    ("M d, H:i", "d-m-Y H:i"),
    ("d M, Y", "d-m-Y"),
    ("d M Y", "d-m-Y"),
    ("M d, Y", "d-m-Y"),
    ("d/m/Y", "d-m-Y"),
    ("d-m-y", "d-m-Y"),
    ("d M", "d-m"),  # day-month without year → still numeric
    ("M d", "d-m"),
]

KEEP = {
    "Y-m-d",
    "H:i",
    "H:i:s",
    "F Y",
    "M Y",
    "D",
    "r",
    "DATETIME_FORMAT",
    "d-m-Y",
    "d-m-Y H:i",
    "d-m-Y H:i:s",
    "d-m-Y g:i A",
}

pat = re.compile(r"""\|date:(["'])([^"']+)\1""")


def rewrite_format(fmt: str) -> str:
    if fmt in KEEP or fmt.startswith("Y-m-d"):
        return fmt
    out = fmt
    for old, new in REPLACEMENTS:
        if old in out:
            out = out.replace(old, new)
    return out


def main() -> None:
    changed_files = 0
    replacements = 0
    for path in ROOT.rglob("*.html"):
        if any(x in path.parts for x in (".venv", "node_modules", "artifacts", "scripts")):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")

        def _sub(m: re.Match) -> str:
            nonlocal replacements
            q, fmt = m.group(1), m.group(2)
            new = rewrite_format(fmt)
            if new != fmt:
                replacements += 1
            return f"|date:{q}{new}{q}"

        new_text = pat.sub(_sub, text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            changed_files += 1
            print(f"updated {path.relative_to(ROOT)}")
    print(f"files={changed_files} replacements={replacements}")


if __name__ == "__main__":
    main()
