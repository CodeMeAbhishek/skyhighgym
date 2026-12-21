"""Inclusive membership end dates: last valid day is one day before the next anniversary."""

from __future__ import annotations

from datetime import timedelta
from typing import Optional

from dateutil.relativedelta import relativedelta


def end_date_for_duration(start_date, duration_value, duration_unit='months', add_on_days: int = 0):
    """Return the inclusive end date for a package duration starting on ``start_date``.

    A monthly plan starting 15 Jan ends 14 Feb (the day before the same date next month).
    Add-on days are applied after that inclusive end.
    """
    if not start_date:
        return None
    value = int(duration_value or 1)
    unit = (duration_unit or 'months').strip().lower()
    if unit in ('days', 'day'):
        end = start_date + timedelta(days=value)
    elif unit in ('weeks', 'week'):
        end = start_date + timedelta(weeks=value)
    else:
        end = start_date + relativedelta(months=value)
    end = end - timedelta(days=1)
    if add_on_days:
        end = end + timedelta(days=int(add_on_days))
    return end


def end_date_for_plan(plan: str, start_date, months_duration: Optional[int] = None):
    """Inclusive end date for the legacy plan labels used when no package is selected."""
    if plan == '1 Day':
        return end_date_for_duration(start_date, 1, 'days')
    if plan == 'Monthly':
        return end_date_for_duration(start_date, 1, 'months')
    if plan == 'Quarterly':
        return end_date_for_duration(start_date, 3, 'months')
    if plan == 'Annual':
        return end_date_for_duration(start_date, 12, 'months')
    if plan == 'Custom':
        return end_date_for_duration(start_date, months_duration or 1, 'months')
    return end_date_for_duration(start_date, 1, 'months')
