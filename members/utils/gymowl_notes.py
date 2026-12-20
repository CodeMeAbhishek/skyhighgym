"""Strip prior-provider (GymOWl) import/audit lines from payment & membership notes.

Customer-facing Comment / Remark must not show GymOWl provenance. Real staff
notes (Sale type, Closed by, free text) are kept.
"""

from __future__ import annotations

import re

# Whole-line GymOWl / import audit markers (case-insensitive).
_GYMOWL_AUDIT_LINE_RE = re.compile(
    r'(?i)^\s*('
    r'GymOWl\b'
    r'|\[(?:delta-import|import|gymowl-dues-reconcile)\b'
    r'|Imported from GymOWl\b'
    r')'
)


def is_gymowl_audit_note_line(line: str) -> bool:
    """True when a notes line is GymOWl/import provenance, not a customer comment."""
    return bool(_GYMOWL_AUDIT_LINE_RE.match((line or '').strip()))


def strip_gymowl_audit_notes(notes: str | None) -> str:
    """Return notes with GymOWl/import audit lines removed (keep other lines)."""
    if not notes:
        return ''
    kept = [
        ln.rstrip()
        for ln in str(notes).splitlines()
        if ln.strip()
        and not is_gymowl_audit_note_line(ln)
        and '[combined-into:' not in ln
    ]
    return '\n'.join(kept).strip()
