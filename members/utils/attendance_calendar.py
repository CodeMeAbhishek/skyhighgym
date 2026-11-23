"""Build 30-day attendance calendar + streak stats for member profiles."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from members.models import AttendanceRecord


def max_present_streak(present_dates: list[date] | set[date]) -> int:
    if not present_dates:
        return 0
    ordered = sorted(present_dates)
    best = cur = 1
    for i in range(1, len(ordered)):
        if (ordered[i] - ordered[i - 1]).days == 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    return best


def current_present_streak(present_dates: set[date], today: date | None = None) -> int:
    today = today or date.today()
    if today not in present_dates and (today - timedelta(days=1)) not in present_dates:
        return 0
    cur = 0
    d = today if today in present_dates else today - timedelta(days=1)
    while d in present_dates:
        cur += 1
        d -= timedelta(days=1)
    return cur


def build_attendance_calendar(member, days: int = 30, today: date | None = None) -> dict[str, Any]:
    """Return calendar cells + streak stats for the last `days` days inclusive."""
    today = today or date.today()
    days = max(1, min(int(days), 90))
    start = today - timedelta(days=days - 1)

    records = {
        r.date: r
        for r in AttendanceRecord.objects.filter(
            member=member,
            date__gte=start,
            date__lte=today,
        )
    }

    cells = []
    present_dates: set[date] = set()
    present_count = absent_count = 0
    d = start
    while d <= today:
        rec = records.get(d)
        if rec and rec.status == AttendanceRecord.STATUS_PRESENT:
            status = 'present'
            present_count += 1
            present_dates.add(d)
        elif rec and rec.status == AttendanceRecord.STATUS_ABSENT:
            status = 'absent'
            absent_count += 1
        else:
            status = 'unmarked'
        cells.append(
            {
                'date': d,
                'status': status,
                'label': d.strftime('%d'),
                'weekday': d.strftime('%a'),
                'title': f'{d.isoformat()} — {status}',
            }
        )
        d += timedelta(days=1)

    return {
        'start': start,
        'end': today,
        'days': days,
        'cells': cells,
        'present_count': present_count,
        'absent_count': absent_count,
        'max_streak': max_present_streak(present_dates),
        'current_streak': current_present_streak(present_dates, today),
    }
