"""Normalize member phones (E.164) and terminal PINs (10-digit keypad)."""

from __future__ import annotations

import re
from typing import Any, Optional


def digits_only(raw: Any) -> str:
    """Strip to decimal digits only."""
    if raw is None:
        return ''
    return re.sub(r'\D', '', str(raw).strip())


def _ten_digit_india_mobile(raw: Any) -> Optional[str]:
    """
    Return a canonical 10-digit Indian mobile, or None if empty.

    Accepts 10 digits, 12 digits starting with 91, 11 digits starting with 0,
    or E.164-style values such as +919876543210.
    Raises ValueError if non-empty but invalid.
    """
    digits = digits_only(raw)
    if not digits:
        return None
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError('Phone number must be exactly 10 digits when provided.')
    return digits


def normalize_member_phone(raw: Any) -> Optional[str]:
    """
    Return canonical E.164 India mobile (+91XXXXXXXXXX), or None if empty.

    Raises ValueError if non-empty but invalid.
    """
    ten = _ten_digit_india_mobile(raw)
    if ten is None:
        return None
    return f'+91{ten}'


def terminal_pin(raw: Any) -> Optional[str]:
    """
    Return the 10-digit eSSL terminal User ID / PIN for a phone value.

    Device firmware requires numeric PINs (no +91 prefix).
    Raises ValueError if non-empty but invalid.
    """
    return _ten_digit_india_mobile(raw)


def phone_lookup_candidates(pin_or_phone: Any) -> list[str]:
    """
    Candidate strings for matching ATTLOG PIN / phone lookups.

    Includes 10-digit forms, E.164 (+91…), and 91-prefixed digits.
    """
    digits = digits_only(pin_or_phone)
    if not digits:
        return []
    out: list[str] = []
    seen: set[str] = set()

    def _add(value: str) -> None:
        if value and value not in seen:
            seen.add(value)
            out.append(value)

    _add(digits)
    if len(digits) > 10:
        _add(digits[-10:])
    if len(digits) == 12 and digits.startswith('91'):
        _add(digits[2:])
        _add(f'+91{digits[2:]}')
    if len(digits) == 10:
        _add(f'+91{digits}')
        _add(f'91{digits}')
    return out
