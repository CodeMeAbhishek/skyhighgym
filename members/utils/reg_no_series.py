"""Atomic, never-reuse member registration number allocation."""

from __future__ import annotations

import re
from typing import Optional

from django.db import transaction
from django.db.models import IntegerField
from django.db.models.functions import Cast, Length, Substr

VALID_SERIES = frozenset({'A', 'B', 'C', 'D', 'E', 'NUM', 'UQ'})

# Admission, reissue, transfer quick-add (not the directory filter list).
REG_NO_SERIES_FORM_CHOICES = [
    ('NUM', 'Numeric Series (e.g., 1, 2, 3...)'),
    ('A', 'A Series (e.g., A1, A2, A3...)'),
    ('B', 'B Series (e.g., B1, B2, B3...)'),
    ('C', 'C Series (e.g., C1, C2, C3...)'),
    ('D', 'D Series (e.g., D1, D2, D3...)'),
    ('E', 'E Series (e.g., E1, E2, E3...)'),
    ('UQ', 'UQ Series (e.g., UQ-1, UQ-2, UQ-3...)'),
]


def series_key_from_reg_no(reg_no: Optional[str]) -> str:
    """Derive series key from an existing registration number."""
    raw = (reg_no or '').strip().upper()
    if not raw:
        return ''
    if raw.isdigit():
        return 'NUM'
    if raw.startswith('UQ'):
        return 'UQ'
    if len(raw) >= 2 and raw[0] in 'ABCDE' and raw[1:].isdigit():
        return raw[0]
    return 'OTHER'


def normalize_reg_series(raw: Optional[str]) -> str:
    text = (raw or 'A').strip().upper()
    if text in VALID_SERIES:
        return text
    if len(text) == 1 and text.isalpha():
        return text
    return 'A'


def format_reg_no(series_key: str, number: int) -> str:
    n = int(number)
    if series_key == 'NUM':
        return str(n)
    if series_key == 'UQ':
        return f'UQ-{n}'
    return f'{series_key}{n}'


def _seed_from_existing_members(series_key: str) -> int:
    """Highest numeric suffix already used for this series."""
    from members.models import Member

    if series_key == 'NUM':
        qs = Member.all_objects.filter(reg_no__regex=r'^[0-9]+$')
        if not qs.exists():
            return 0
        highest = qs.annotate(num_value=Cast('reg_no', IntegerField())).order_by('-num_value').first()
        try:
            return int(highest.reg_no)
        except (TypeError, ValueError, AttributeError):
            return 0

    if series_key == 'UQ':
        latest = 0
        for raw in Member.all_objects.filter(reg_no__iregex=r'^UQ-?[0-9]+$').values_list('reg_no', flat=True):
            num_str = str(raw or '').replace('UQ-', '').replace('UQ', '')
            try:
                latest = max(latest, int(num_str))
            except (TypeError, ValueError):
                continue
        return latest

    # Letter series A1, B12, …
    prefix = series_key
    qs = Member.all_objects.filter(reg_no__regex=rf'^{re.escape(prefix)}[0-9]+$')
    if not qs.exists():
        return 0
    highest = qs.annotate(
        num_value=Cast(Substr('reg_no', 2, Length('reg_no')), IntegerField())
    ).order_by('-num_value').first()
    try:
        return int(highest.reg_no[1:])
    except (TypeError, ValueError, AttributeError):
        return 0


@transaction.atomic
def allocate_reg_no(selected_series: Optional[str] = None) -> str:
    """
    Allocate the next registration number under row lock.

    Counter is per series (A–E / NUM / UQ) and only moves forward.
    Already-used numbers (including orphans after deletes) are skipped.
    """
    from members.models import Member, RegNoSeries

    key = normalize_reg_series(selected_series)
    series, created = RegNoSeries.objects.select_for_update().get_or_create(
        key=key,
        defaults={'next_number': 1},
    )

    if created or series.next_number < 1:
        seeded = _seed_from_existing_members(key)
        series.next_number = max(int(series.next_number or 1), seeded + 1)

    # Hard cap avoids infinite loop if data is pathological.
    for _ in range(10_000):
        number = int(series.next_number)
        series.next_number = number + 1
        candidate = format_reg_no(key, number)
        if not Member.all_objects.filter(reg_no__iexact=candidate).exists():
            series.save(update_fields=['next_number', 'updated_at'])
            return candidate

    # Fallback — should be unreachable
    from datetime import datetime
    import random

    stamp = datetime.now().strftime('%m%d%H%M%S')
    suffix = random.randint(10, 99)
    fallback = format_reg_no(key, int(f'{stamp}{suffix}'[-8:]))
    while Member.all_objects.filter(reg_no__iexact=fallback).exists():
        suffix = random.randint(10, 99)
        fallback = format_reg_no(key, int(f'{stamp}{suffix}'[-8:]))
    series.save(update_fields=['next_number', 'updated_at'])
    return fallback
