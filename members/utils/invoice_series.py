"""Atomic, never-reuse invoice / bill number allocation (GymOWl FY format)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional, Union

from django.db import transaction

DateLike = Union[date, datetime, None]

DEFAULT_INVOICE_PREFIX = 'SHGF'


def indian_fy_label(when: DateLike = None) -> str:
    """Indian financial year label Apr–Mar, e.g. 15-Nov-2026 → ``2026-27``."""
    d = when.date() if isinstance(when, datetime) else (when or date.today())
    start_year = d.year if d.month >= 4 else d.year - 1
    return f'{start_year}-{str(start_year + 1)[-2:]}'


def normalize_invoice_prefix(raw: Optional[str]) -> str:
    text = (raw or '').strip().upper()
    # Letters/digits only; GymOWl-style short gym code (e.g. SHGF).
    text = re.sub(r'[^A-Z0-9]', '', text)
    return text or DEFAULT_INVOICE_PREFIX


def format_fy_invoice_number(prefix: str, fy: str, number: int) -> str:
    return f'{normalize_invoice_prefix(prefix)}/{fy}/{int(number)}'


def resolved_invoice_prefix(prefix: Optional[str] = None) -> str:
    if prefix is not None and str(prefix).strip():
        return normalize_invoice_prefix(prefix)
    try:
        from members.models import GymTaxSettings

        stored = (GymTaxSettings.load().invoice_prefix or '').strip()
        if stored:
            return normalize_invoice_prefix(stored)
    except Exception:
        pass
    return DEFAULT_INVOICE_PREFIX


def _seed_from_existing_payments(fy: str) -> int:
    """Highest sequence among issued ``*/{fy}/N`` bills for this financial year."""
    from members.models import PaymentHistory

    latest = 0
    pattern = re.compile(rf'^[^/\s]+/{re.escape(fy)}/(\d+)$')
    qs = (
        PaymentHistory.all_objects.exclude(invoice_number='')
        .exclude(invoice_number__isnull=True)
        .values_list('invoice_number', flat=True)
    )
    for raw in qs.iterator():
        match = pattern.match(str(raw or '').strip())
        if not match:
            continue
        try:
            latest = max(latest, int(match.group(1)))
        except (TypeError, ValueError):
            continue
    return latest


def peek_next_invoice_number(
    *,
    prefix: Optional[str] = None,
    when: DateLike = None,
) -> str:
    """Non-allocating preview of the next bill number (settings UI)."""
    from members.models import InvoiceSeries

    fy = indian_fy_label(when)
    resolved = resolved_invoice_prefix(prefix)
    series_key = f'fy:{fy}'
    series = InvoiceSeries.objects.filter(key=series_key).first()
    if series is not None and int(series.next_number or 0) >= 1:
        number = int(series.next_number)
    else:
        number = _seed_from_existing_payments(fy) + 1
    return format_fy_invoice_number(resolved, fy, max(number, 1))


@transaction.atomic
def allocate_invoice_number(
    series_key: Optional[str] = None,
    prefix: Optional[str] = None,
    *,
    when: DateLike = None,
) -> str:
    """
    Allocate the next invoice number under row lock.

    Format matches GymOWl: ``PREFIX/YYYY-YY/N`` (Indian FY Apr–Mar; N not zero-padded).
    Counter is per financial year and only moves forward (deletes never free a number).
    Legacy ``INV-######`` values already stored on payments are left unchanged.
    """
    from members.models import InvoiceSeries

    fy = indian_fy_label(when)
    resolved = resolved_invoice_prefix(prefix)
    key = (series_key or '').strip() or f'fy:{fy}'

    series, created = InvoiceSeries.objects.select_for_update().get_or_create(
        key=key,
        defaults={
            'prefix': resolved,
            'next_number': 1,
        },
    )
    if series.prefix != resolved:
        series.prefix = resolved

    if created or series.next_number < 1:
        seeded = _seed_from_existing_payments(fy)
        series.next_number = max(int(series.next_number or 1), seeded + 1)

    from members.models import PaymentHistory

    # Skip any number already issued (imports / manual rows / lagging counter).
    while True:
        number = int(series.next_number)
        series.next_number = number + 1
        candidate = format_fy_invoice_number(series.prefix, fy, number)
        if not PaymentHistory.all_objects.filter(invoice_number=candidate).exists():
            series.save(update_fields=['prefix', 'next_number', 'updated_at'])
            return candidate
        # Collision: bump and continue under the same row lock.


def next_invoice_number() -> str:
    """Public alias used across sale / freeze / transfer / upgrade paths."""
    return allocate_invoice_number()
